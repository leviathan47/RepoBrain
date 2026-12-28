import json
import logging
import re
import tomllib
import xml.etree.ElementTree as ElementTree

from pathlib import Path
from typing import Iterable

from pathspec import GitIgnoreSpec

from repodossier.core.privacy import is_likely_secret_file
from repodossier.core.privacy import sanitize_metadata


logger = logging.getLogger(__name__)

FRAMEWORKS = {
    "python": {
        "fastapi": "FastAPI",
        "django": "Django",
        "flask": "Flask",
        "starlette": "Starlette",
    },
    "javascript": {
        "@angular/core": "Angular",
        "@nestjs/core": "NestJS",
        "angular": "Angular",
        "express": "Express",
        "fastify": "Fastify",
        "next": "Next.js",
        "nuxt": "Nuxt",
        "react": "React",
        "svelte": "Svelte",
        "vite": "Vite",
        "vue": "Vue",
    },
    "rust": {
        "actix-web": "Actix Web",
        "axum": "Axum",
        "rocket": "Rocket",
    },
    "ruby": {"rails": "Ruby on Rails"},
    "php": {"laravel/framework": "Laravel", "symfony/framework-bundle": "Symfony"},
    "java": {
        "org.springframework.boot:spring-boot-starter": "Spring Boot",
        "org.springframework.boot:spring-boot-starter-web": "Spring Boot",
    },
    "go": {
        "github.com/gin-gonic/gin": "Gin",
        "github.com/labstack/echo/v4": "Echo",
        "github.com/labstack/echo": "Echo",
    },
}
LIBRARIES = {
    "python": {
        "httpx": "HTTPX",
        "numpy": "NumPy",
        "pandas": "pandas",
        "pydantic": "Pydantic",
        "pytest": "pytest",
        "requests": "Requests",
        "sqlalchemy": "SQLAlchemy",
    },
    "javascript": {
        "@prisma/client": "Prisma",
        "axios": "Axios",
        "lodash": "Lodash",
        "prisma": "Prisma",
        "zod": "Zod",
    },
    "rust": {
        "serde": "Serde",
        "tokio": "Tokio",
    },
    "java": {
        "com.fasterxml.jackson.core:jackson-databind": "Jackson",
        "org.junit.jupiter:junit-jupiter": "JUnit",
    },
    "go": {
        "github.com/jackc/pgx/v5": "pgx",
        "github.com/stretchr/testify": "Testify",
    },
}

_MANIFEST_ORDER = {
    "requirements.txt": 0,
    "package.json": 1,
    "pyproject.toml": 2,
    "Cargo.toml": 3,
}
_DEPENDENCY_LINE = re.compile(
    r"^([A-Za-z0-9][A-Za-z0-9_.-]*)(?:\[[^\]]+\])?\s*(.*)$"
)


def normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.lower())


def _catalog_match(catalog: dict[str, str], dependency_name: str) -> str | None:
    normalized_name = normalize_name(dependency_name)
    return next(
        (
            value
            for name, value in catalog.items()
            if normalize_name(name) == normalized_name
        ),
        None,
    )


def _dependency(name: str, version: object) -> dict[str, str]:
    return {
        "name": sanitize_metadata(name),
        "version": sanitize_metadata(version),
    }


def parse_requirements(path: Path) -> list[dict[str, str]]:
    dependencies = []
    for line in path.read_text(
        encoding="utf-8", errors="replace"
    ).splitlines():
        line = re.split(r"(?:^|\s)#", line, maxsplit=1)[0].rstrip("\\ \t").strip()
        line = re.split(r"\s--hash\b", line, maxsplit=1)[0]
        if not line or line.startswith("-"):
            continue
        match = _DEPENDENCY_LINE.match(line)
        if match and "://" not in match.group(2):
            dependencies.append(
                {"name": match.group(1), "version": match.group(2).strip()}
            )
    return dependencies


def parse_package_json(path: Path) -> list[dict[str, str]]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    dependencies: dict[str, str] = {}
    if not isinstance(data, dict):
        return []
    for section in (
        "dependencies",
        "devDependencies",
        "peerDependencies",
        "optionalDependencies",
    ):
        values = data.get(section, {})
        if not isinstance(values, dict):
            continue
        for name, version in values.items():
            dependencies.setdefault(name, str(version))
    return [_dependency(name, version) for name, version in sorted(dependencies.items())]


def _add_python_requirements(
    dependencies: list[dict[str, str]],
    items: object,
) -> None:
    if not isinstance(items, list):
        return
    for item in items:
        if not isinstance(item, str):
            continue
        match = _DEPENDENCY_LINE.match(item)
        if match:
            dependencies.append(
                {
                    "name": match.group(1),
                    "version": item[len(match.group(1)) :].strip(),
                }
            )


def _add_python_dependency_map(
    dependencies: list[dict[str, str]],
    items: object,
) -> None:
    if not isinstance(items, dict):
        return
    for name, version in items.items():
        if name.lower() == "python":
            continue
        if isinstance(version, dict):
            version = version.get("version", "unspecified")
        dependencies.append(_dependency(name, version))


def parse_toml(path: Path, ecosystem: str) -> list[dict[str, str]]:
    with path.open("rb") as file:
        data = tomllib.load(file)
    dependencies: list[dict[str, str]] = []

    if ecosystem == "python":
        project = data.get("project", {})
        if isinstance(project, dict):
            _add_python_requirements(dependencies, project.get("dependencies", []))
            optional = project.get("optional-dependencies", {})
            if isinstance(optional, dict):
                for group in optional.values():
                    _add_python_requirements(dependencies, group)

        poetry = data.get("tool", {}).get("poetry", {})
        if isinstance(poetry, dict):
            values = poetry.get("dependencies", {})
            _add_python_dependency_map(dependencies, values)
            _add_python_dependency_map(
                dependencies,
                poetry.get("dev-dependencies", {}),
            )
            groups = poetry.get("group", {})
            if isinstance(groups, dict):
                for group in groups.values():
                    if isinstance(group, dict):
                        _add_python_dependency_map(
                            dependencies,
                            group.get("dependencies", {}),
                        )

        pdm = data.get("tool", {}).get("pdm", {})
        if isinstance(pdm, dict):
            _add_python_dependency_map(
                dependencies,
                pdm.get("dependencies", {}),
            )
            dev_values = pdm.get("dev-dependencies", {})
            if isinstance(dev_values, dict):
                for group in dev_values.values():
                    if isinstance(group, dict):
                        _add_python_dependency_map(dependencies, group)
                    else:
                        _add_python_requirements(dependencies, group)

        groups = data.get("dependency-groups", {})
        if isinstance(groups, dict):
            for group in groups.values():
                _add_python_requirements(dependencies, group)

    elif ecosystem == "rust":
        for section in ("dependencies", "dev-dependencies", "build-dependencies"):
            values = data.get(section, {})
            if not isinstance(values, dict):
                continue
            for name, version in values.items():
                if isinstance(version, dict):
                    version = version.get("version", "unspecified")
                dependencies.append(_dependency(name, version))

    return dependencies


def parse_pipfile_data(data: dict) -> list[dict[str, str]]:
    dependencies = []
    for section in ("packages", "dev-packages"):
        values = data.get(section, {})
        if not isinstance(values, dict):
            continue
        for name, version in values.items():
            if isinstance(version, dict):
                version = version.get("version", "unspecified")
            dependencies.append(_dependency(name, version))
    return dependencies


def parse_go_mod(path: Path) -> list[dict[str, str]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    pattern = re.compile(
        r"^\s*([A-Za-z0-9._~/-]+)\s+(v[^\s]+)", re.MULTILINE
    )
    in_require_block = False
    dependencies = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("require ("):
            in_require_block = True
            continue
        if in_require_block and stripped == ")":
            in_require_block = False
            continue
        candidate = stripped if in_require_block else (
            stripped[len("require ") :] if stripped.startswith("require ") else ""
        )
        match = pattern.match(candidate)
        if match:
            dependencies.append(_dependency(match.group(1), match.group(2)))
    return dependencies


def parse_gemfile(path: Path) -> list[dict[str, str]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    pattern = re.compile(
        r"""^\s*gem\s+['"]([^'"]+)['"](?:\s*,\s*['"]([^'"]+)['"])?""",
        re.MULTILINE,
    )
    return [
        _dependency(name, version or "")
        for name, version in pattern.findall(text)
    ]


def parse_composer_json(path: Path) -> list[dict[str, str]]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        return []
    dependencies = {}
    for section in ("require", "require-dev"):
        values = data.get(section, {})
        if isinstance(values, dict):
            dependencies.update(values)
    return [
        _dependency(name, version)
        for name, version in sorted(dependencies.items())
        if name.lower() != "php"
    ]


def parse_maven_xml(path: Path) -> list[dict[str, str]]:
    tree = ElementTree.parse(path)
    dependencies = []
    for element in tree.iter():
        if element.tag.rsplit("}", 1)[-1] != "dependency":
            continue
        values = {
            child.tag.rsplit("}", 1)[-1]: (child.text or "").strip()
            for child in element
        }
        group = values.get("groupId")
        artifact = values.get("artifactId")
        if group and artifact:
            dependencies.append(
                _dependency(
                    f"{group}:{artifact}",
                    values.get("version", "unspecified"),
                )
            )
    return dependencies


def parse_gradle(path: Path) -> list[dict[str, str]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    pattern = re.compile(
        r"""(?:implementation|api|compileOnly|runtimeOnly|testImplementation)\s*"""
        r"""(?:\(\s*['"]([^'"]+)['"]\s*\)|['"]([^'"]+)['"])"""
    )
    dependencies = []
    for first, second in pattern.findall(text):
        coordinates = first or second
        parts = coordinates.split(":")
        if len(parts) >= 3:
            dependencies.append(
                _dependency(":".join(parts[:2]), parts[2])
            )
    return dependencies


def _manifest_paths(root: Path) -> list[Path]:
    paths = [
        root / filename
        for filename in (
            "package.json",
            "pyproject.toml",
            "Cargo.toml",
            "go.mod",
            "Gemfile",
            "composer.json",
            "pom.xml",
            "build.gradle",
            "build.gradle.kts",
            "Pipfile",
        )
    ]
    paths.extend(root.glob("requirements*.txt"))
    return sorted(
        set(paths),
        key=lambda path: (
            _MANIFEST_ORDER.get(path.name, 10),
            path.name.lower(),
        ),
    )


def _manifest_ecosystem(filename: str) -> str:
    if filename == "package.json":
        return "javascript"
    if filename == "Cargo.toml":
        return "rust"
    if filename == "go.mod":
        return "go"
    if filename == "Gemfile":
        return "ruby"
    if filename == "composer.json":
        return "php"
    if filename in {"pom.xml", "build.gradle", "build.gradle.kts"}:
        return "java"
    return "python"


def _parse_manifest(path: Path, ecosystem: str) -> list[dict[str, str]]:
    if path.name.startswith("requirements") and path.suffix == ".txt":
        return parse_requirements(path)
    if path.name == "package.json":
        return parse_package_json(path)
    if path.name == "composer.json":
        return parse_composer_json(path)
    if path.name == "Cargo.toml":
        return parse_toml(path, ecosystem)
    if path.name == "go.mod":
        return parse_go_mod(path)
    if path.name == "Gemfile":
        return parse_gemfile(path)
    if path.name == "pom.xml":
        return parse_maven_xml(path)
    if path.name in {"build.gradle", "build.gradle.kts"}:
        return parse_gradle(path)
    if path.name == "Pipfile":
        return parse_pipfile_data(tomllib.loads(path.read_text(encoding="utf-8")))
    return parse_toml(path, ecosystem)


def _root_ignore_rules(root: Path, max_file_size: int) -> GitIgnoreSpec | None:
    """Return the root ignore rules, or None when no manifest may be read."""
    ignore_file = root / ".gitignore"
    if ignore_file.is_symlink():
        logger.warning("Skipping manifests because root .gitignore is a symlink")
        return None
    if not ignore_file.is_file():
        return GitIgnoreSpec.from_lines([])
    try:
        if ignore_file.stat(follow_symlinks=False).st_size > max_file_size:
            logger.warning("Skipping manifests because root .gitignore exceeds the size limit")
            return None
        return GitIgnoreSpec.from_lines(
            ignore_file.read_text(encoding="utf-8", errors="replace").splitlines()
        )
    except OSError as error:
        logger.warning(
            "Skipping manifests because root ignore rules are unreadable (%s)",
            type(error).__name__,
        )
        return None


def detect_dependencies(
    root: Path,
    max_file_size: int = 1_000_000,
    manifest_files: Iterable[Path] | None = None,
) -> dict:
    root = Path(root).expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"Not a directory: {root}")
    if max_file_size <= 0:
        raise ValueError("max_file_size must be greater than zero")

    manifests = []
    all_dependencies = []
    if manifest_files is None:
        paths = _manifest_paths(root)
    else:
        paths = []
        for relative_path in manifest_files:
            relative_path = Path(relative_path)
            if (
                relative_path.is_absolute()
                or ".." in relative_path.parts
                or not relative_path.parts
            ):
                continue
            paths.append(root / relative_path)

    ignore_rules = _root_ignore_rules(root, max_file_size) if paths else None
    if ignore_rules is None:
        paths = []
    for path in paths:
        relative_path = path.relative_to(root)
        if (
            any(
                (root.joinpath(*relative_path.parts[:index])).is_symlink()
                for index in range(1, len(relative_path.parts) + 1)
            )
            or is_likely_secret_file(relative_path)
            or ignore_rules.check_file(relative_path.as_posix()).include
            or not path.is_file()
        ):
            continue
        try:
            if path.stat(follow_symlinks=False).st_size > max_file_size:
                logger.warning(
                    "Skipping oversized dependency manifest %s",
                    relative_path.as_posix(),
                )
                continue
            ecosystem = _manifest_ecosystem(path.name)
            dependencies = _parse_manifest(path, ecosystem)
        except (
            OSError,
            ValueError,
            TypeError,
            AttributeError,
            ElementTree.ParseError,
        ) as error:
            logger.warning(
                "Unable to parse dependency manifest %s (%s)",
                relative_path.as_posix(),
                type(error).__name__,
            )
            continue

        manifests.append(
            {
                "file": relative_path.as_posix(),
                "ecosystem": ecosystem,
                "dependency_count": len(dependencies),
            }
        )
        for dependency in dependencies:
            dependency["ecosystem"] = ecosystem
            dependency["source"] = relative_path.as_posix()
            all_dependencies.append(dependency)

    detected_frameworks = {}
    detected_libraries = {}
    for dependency in all_dependencies:
        ecosystem = dependency["ecosystem"]
        framework = _catalog_match(
            FRAMEWORKS.get(ecosystem, {}),
            dependency["name"],
        )
        if framework:
            detected_frameworks.setdefault(framework, set()).add(dependency["source"])
        library = _catalog_match(
            LIBRARIES.get(ecosystem, {}),
            dependency["name"],
        )
        if library:
            detected_libraries.setdefault(library, set()).add(dependency["source"])

    frameworks = [
        {"name": name, "detected_from": sorted(sources)}
        for name, sources in sorted(detected_frameworks.items())
    ]
    libraries = [
        {"name": name, "detected_from": sorted(sources)}
        for name, sources in sorted(detected_libraries.items())
    ]
    return {
        "manifests": manifests,
        "total_dependencies": len(all_dependencies),
        "dependencies": all_dependencies,
        "frameworks": frameworks,
        "libraries": libraries,
    }
