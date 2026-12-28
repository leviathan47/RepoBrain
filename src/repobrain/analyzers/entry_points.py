import json
import re
from pathlib import Path
from typing import Iterable

from repobrain.analyzers.source_utils import read_source_file


_ENTRY_NAMES = {
    "app.py",
    "asgi.py",
    "cli.py",
    "__main__.py",
    "index.js",
    "index.ts",
    "main.js",
    "main.py",
    "main.rs",
    "main.ts",
    "manage.py",
    "server.js",
    "server.ts",
    "wsgi.py",
    "program.cs",
}
_PATTERNS = {
    ".py": [
        (r"if\s+__name__\s*==\s*['\"]__main__['\"]", "Python main guard"),
        (r"(?:FastAPI|Flask|Django)\s*\(", "web application construction"),
        (r"(?:uvicorn|app)\.run\s*\(", "application server startup"),
        (r"execute_from_command_line\s*\(", "Django management startup"),
        (r"get_(?:asgi|wsgi)_application\s*\(", "Django application startup"),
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
    ".go": [(r"\bfunc\s+main\s*\(", "Go main function")],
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


def _package_entry_declarations(
    root: Path,
    allowed_files: set[Path],
) -> dict[str, list[str]]:
    declarations: dict[str, list[str]] = {}
    for manifest in sorted(allowed_files):
        if manifest.name != "package.json":
            continue
        for entry, field in _manifest_entries(root, manifest):
            path = (manifest.parent / entry).as_posix()
            declarations.setdefault(path, []).append(
                f"Declared by {manifest.as_posix()} {field}"
            )
    return declarations


def _manifest_entries(root: Path, manifest: Path) -> list[tuple[str, str]]:
    if manifest.is_absolute() or ".." in manifest.parts:
        return []
    package_file = root / manifest
    try:
        if (
            any((root / path).is_symlink() for path in (manifest, *manifest.parents))
            or not package_file.is_file()
            or package_file.stat(follow_symlinks=False).st_size > 1_000_000
        ):
            return []
        data = json.loads(package_file.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return []
    if not isinstance(data, dict):
        return []
    entries = []
    main = data.get("main")
    if isinstance(main, str) and _safe_relative_declaration(main):
        entries.append((main, "main"))
    scripts = data.get("scripts", {})
    if isinstance(scripts, dict):
        for script_name in ("start", "serve"):
            script = scripts.get(script_name)
            if isinstance(script, str):
                match = re.search(
                    r"(?:node|tsx|ts-node|vite|next)\s+([./\w-]+\.(?:js|mjs|cjs|ts))",
                    script,
                )
                if match and _safe_relative_declaration(match.group(1)):
                    entries.append((match.group(1), f"{script_name} script"))
    return entries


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
    declarations = _package_entry_declarations(root, file_paths)
    results = []
    for relative_path in sorted(file_paths):
        if relative_path.name.lower() not in _ENTRY_NAMES:
            if relative_path.as_posix() not in declarations:
                continue

        content = read_source_file(root, relative_path, max_file_size)
        if content is None:
            continue
        evidence = list(declarations.get(relative_path.as_posix(), []))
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
                }
            )
    return sorted(
        results,
        key=lambda item: (-item["confidence"], item["path"]),
    )
