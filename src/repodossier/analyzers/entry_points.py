import re
import tomllib
from pathlib import Path
from typing import Iterable

from repodossier.analyzers.source_utils import (
    is_auxiliary_path,
    read_source_file,
    read_text_file,
)
from repodossier.graph.packages import built_source_candidates, load_json


_ENTRY_NAMES = {
    "app.py",
    "asgi.py",
    "cli.py",
    "__main__.py",
    "index.js",
    "index.jsx",
    "index.mjs",
    "index.php",
    "index.ts",
    "index.tsx",
    "main.js",
    "main.jsx",
    "main.mjs",
    "main.py",
    "main.rs",
    "main.ts",
    "main.tsx",
    "manage.py",
    "server.js",
    "server.mjs",
    "server.ts",
    "wsgi.py",
    "program.cs",
}
_START_COMMAND = re.compile(
    r"(?:node|nodemon|tsx|ts-node|bun|vite|next)(?:\s+run)?(?:\s+--?[\w=:-]+)*"
    r"\s+([./\w-]+\.(?:js|mjs|cjs|ts|tsx))"
)
# Any file of these languages can start a program, so the name is not required.
_ANY_NAME_SUFFIXES = {".go", ".java"}
_PATTERNS = {
    ".py": [
        (r"if\s+__name__\s*==\s*['\"]__main__['\"]", "Python main guard"),
        (r"(?<!class )\b(?:FastAPI|Flask|Django)\s*\(", "web application construction"),
        (r"(?:uvicorn|app)\.run\s*\(", "application server startup"),
        (r"(?<!def )\bexecute_from_command_line\s*\(", "Django management startup"),
        (r"(?<!def )\bget_(?:asgi|wsgi)_application\s*\(", "Django application startup"),
    ],
    ".js": [
        (r"\.listen\s*\(", "HTTP server startup"),
        (r"(?:createServer|createApp|createRoot)\s*\(", "application startup"),
        (r"\b(?:express|fastify|createServer)\s*\(", "web server construction"),
    ],
    ".ts": [
        (r"\.listen\s*\(", "HTTP server startup"),
        (r"(?:createServer|createApp|createRoot)\s*\(", "application startup"),
        (r"\b(?:express|fastify)\s*\(", "web server construction"),
    ],
    ".mjs": [
        (r"\.listen\s*\(", "HTTP server startup"),
        (r"\b(?:express|fastify|createServer)\s*\(", "web server construction"),
    ],
    ".jsx": [
        (r"\.listen\s*\(", "HTTP server startup"),
        (r"(?:createServer|createApp|createRoot)\s*\(", "application startup"),
        (r"\b(?:express|fastify|createServer)\s*\(", "web server construction"),
    ],
    ".tsx": [
        (r"\.listen\s*\(", "HTTP server startup"),
        (r"(?:createServer|createApp|createRoot)\s*\(", "application startup"),
        (r"\b(?:express|fastify|createServer)\s*\(", "web server construction"),
    ],
    ".rs": [(r"\bfn\s+main\s*\(", "Rust main function")],
    ".go": [(r"(?ms)^package\s+main\b.*^func\s+main\s*\(", "Go main function")],
    ".java": [
        (r"@SpringBootApplication", "Spring Boot application annotation"),
        (r"public\s+static\s+void\s+main\s*\(", "Java main method"),
    ],
    ".cs": [
        (r"WebApplication\.CreateBuilder", "ASP.NET application startup"),
        (r"static\s+(?:async\s+)?(?:void|Task)\s+Main\s*\(", "C# main method"),
    ],
    ".rb": [(r"\b(?:run|start)\s*(?:\(|$)", "Ruby application startup")],
    ".php": [
        (r"\bRoute::(?:get|post|put|delete)\b|\$app->(?:get|post|run)", "PHP route or app startup")
    ],
}


def _entry_declarations(
    root: Path,
    files: set[Path],
) -> dict[str, list[str]]:
    declarations: dict[str, list[str]] = {}
    for manifest in sorted(files):
        if manifest.is_absolute() or ".." in manifest.parts:
            continue
        if manifest.name == "package.json":
            entries = _package_entries(root, manifest, files)
        elif manifest.name == "pyproject.toml":
            entries = _python_script_entries(root, manifest, files)
        else:
            continue
        for path, field in entries:
            evidence = f"Declared by {manifest.as_posix()} {field}"
            found = declarations.setdefault(path.as_posix(), [])
            if evidence not in found:
                found.append(evidence)
    return declarations


def _package_entries(
    root: Path,
    manifest: Path,
    files: set[Path],
) -> list[tuple[Path, str]]:
    data = load_json(root, manifest)
    directory = manifest.parent
    entries = []
    main = data.get("main")
    # A nested package's "main" is what others import, not a program to start.
    if directory == Path(".") and isinstance(main, str):
        if _safe_relative_declaration(main):
            entries.append((Path(main), "main"))

    commands = data.get("bin")
    commands = commands.values() if isinstance(commands, dict) else [commands]
    for command in commands:
        if not isinstance(command, str) or not _safe_relative_declaration(command):
            continue
        path = directory / command
        if path in files:
            entries.append((path, "bin"))
            continue
        source = next(
            (
                directory / candidate
                for candidate in built_source_candidates(Path(command))
                if directory / candidate in files
            ),
            None,
        )
        if source:
            entries.append(
                (source, f"bin (likely source of {Path(command).as_posix()})")
            )

    scripts = data.get("scripts")
    if isinstance(scripts, dict):
        for script_name in ("start", "serve"):
            script = scripts.get(script_name)
            if isinstance(script, str):
                match = _START_COMMAND.search(script)
                if match and _safe_relative_declaration(match.group(1)):
                    entries.append(
                        (directory / match.group(1), f"{script_name} script")
                    )
    return entries


def _python_script_entries(
    root: Path,
    manifest: Path,
    files: set[Path],
) -> list[tuple[Path, str]]:
    text = read_text_file(root, manifest)
    try:
        data = tomllib.loads(text or "")
    except tomllib.TOMLDecodeError:
        return []
    tool = data.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    entries = []
    for table in (data.get("project"), poetry):
        scripts = table.get("scripts") if isinstance(table, dict) else None
        if not isinstance(scripts, dict):
            continue
        for name, target in scripts.items():
            if not isinstance(target, str):
                continue
            module = Path(*target.partition(":")[0].strip().split("."))
            for base in (manifest.parent, manifest.parent / "src"):
                path = next(
                    (
                        candidate
                        for candidate in (
                            Path(f"{base / module}.py"),
                            base / module / "__init__.py",
                        )
                        if candidate in files
                    ),
                    None,
                )
                if path:
                    entries.append((path, f"script {name}"))
                    break
    return entries


def detect_package_exports(root: Path, files: Iterable[Path]) -> list[dict]:
    """List the files that nested packages publish through "main"."""
    root = Path(root).resolve()
    file_paths = {Path(path) for path in files}
    exports = []
    for manifest in sorted(file_paths):
        if manifest.name != "package.json" or manifest.parent == Path("."):
            continue
        main = load_json(root, manifest).get("main")
        if isinstance(main, str) and _safe_relative_declaration(main):
            path = manifest.parent / main
            if path in file_paths:
                exports.append(
                    {"path": path.as_posix(), "manifest": manifest.as_posix()}
                )
    return exports


def _safe_relative_declaration(value: str) -> bool:
    path = Path(value)
    return not path.is_absolute() and ".." not in path.parts


def detect_entry_points(
    root: Path,
    files: Iterable[Path],
    max_file_size: int = 1_000_000,
) -> list[dict]:
    root = Path(root).resolve()
    file_paths = {Path(path) for path in files}
    declarations = _entry_declarations(root, file_paths)
    results = []
    for relative_path in sorted(file_paths):
        if (
            relative_path.name.lower() not in _ENTRY_NAMES
            and relative_path.suffix.lower() not in _ANY_NAME_SUFFIXES
            and relative_path.parts[-3:-1] != ("src", "bin")
            and relative_path.as_posix() not in declarations
        ):
            continue

        content = read_source_file(root, relative_path, max_file_size)
        if content is None:
            continue
        evidence = list(declarations.get(relative_path.as_posix(), []))
        if relative_path.name == "__main__.py":
            evidence.append("Run by python -m")
        for pattern, description in _PATTERNS.get(relative_path.suffix.lower(), []):
            if re.search(pattern, content, re.IGNORECASE):
                evidence.append(description)

        # A familiar filename is only accepted alongside code or manifest evidence.
        if evidence:
            confidence = min(0.99, 0.55 + (0.12 * (len(evidence) - 1)))
            results.append(
                {
                    "path": relative_path.as_posix(),
                    "language": relative_path.suffix.lstrip(".").lower(),
                    "confidence": round(confidence, 2),
                    "evidence": evidence,
                    "auxiliary": is_auxiliary_path(relative_path),
                }
            )
    return sorted(
        results,
        key=lambda item: (item["auxiliary"], -item["confidence"], item["path"]),
    )
