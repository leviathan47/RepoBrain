import re
from pathlib import Path
from typing import Iterable

from repodossier.analyzers.source_utils import (
    SOURCE_SUFFIXES,
    is_test_name,
    name_words,
    read_source_file,
)


_DATABASE_WORDS = {
    "database",
    "databases",
    "db",
    "migration",
    "migrations",
    "schema",
    "schemas",
}
_DOCUMENT_SUFFIXES = {".adoc", ".md", ".mdx", ".rst", ".txt"}
_LAYERS = {
    "api": {"api", "apis", "route", "routes", "controller", "controllers", "endpoint"},
    "service": {"service", "services", "usecase", "usecases"},
    "data": {"data", "db", "database", "repository", "repositories", "model", "models"},
    "presentation": {"view", "views", "ui", "frontend", "templates", "components"},
}
_ROUTE_MARKERS = (
    r"@\w+\.(?:get|post|put|delete|patch)\s*\(",
    r"\b(?:app|router)\.(?:get|post|put|delete|patch)\s*\(",
    r"@(?:Get|Post|Put|Delete|Request)Mapping\b",
    r"\bRoute::(?:get|post|put|delete)\b",
)


def analyze_architecture(
    root: Path,
    files: Iterable[Path],
    directories: Iterable[Path] = (),
    configuration_files: Iterable[Path] = (),
    dependencies: dict | None = None,
) -> dict:
    root = Path(root).resolve()
    file_paths = sorted({Path(path) for path in files})
    directory_paths = sorted({Path(path) for path in directories})
    source_files = [
        path for path in file_paths if path.suffix.lower() in SOURCE_SUFFIXES
    ]
    source_roots = {
        path.parts[0]
        for path in source_files
        if len(path.parts) > 1
        and path.parts[0].lower()
        in {"src", "app", "apps", "lib", "cmd", "internal", "pkg", "source"}
    }
    if not source_roots:
        source_roots = {
            path.parts[0]
            for path in source_files
            if len(path.parts) > 1
            and path.parts[0].lower() not in {"tests", "test", "docs"}
        }

    known_files = set(file_paths)
    modules = []
    for file_path in file_paths:
        if file_path.name == "__init__.py":
            modules.append(file_path.parent.as_posix() or ".")
    modules.extend(
        directory.as_posix()
        for directory in directory_paths
        if (directory / "index.js") in known_files or (directory / "index.ts") in known_files
    )

    layer_directories: dict[str, list[str]] = {}
    for directory in directory_paths:
        layer_names = {
            layer
            for layer, names in _LAYERS.items()
            if any(part.lower() in names for part in directory.parts)
        }
        for layer in sorted(layer_names):
            layer_directories.setdefault(layer, []).append(directory.as_posix())

    route_files = []
    for path in source_files:
        lower_path = path.as_posix().lower()
        if any(token in lower_path for token in ("route", "controller", "endpoint")):
            route_files.append(path.as_posix())
            continue
        content = read_source_file(root, path)
        if content and any(re.search(marker, content, re.IGNORECASE) for marker in _ROUTE_MARKERS):
            route_files.append(path.as_posix())

    test_directories = [
        path.as_posix()
        for path in directory_paths
        if any(is_test_name(part) for part in path.parts)
    ]
    configuration_paths = sorted(
        {Path(path).as_posix() for path in configuration_files}
    )
    database_paths = sorted(
        path.as_posix()
        for path in file_paths
        if path.suffix.lower() not in _DOCUMENT_SUFFIXES
        and any(name_words(part) & _DATABASE_WORDS for part in path.parts)
    )
    database_paths.extend(
        path.as_posix()
        for path in directory_paths
        if path.name.lower()
        in {"database", "db", "migration", "migrations", "models", "schema"}
    )
    dependency_names = {
        item.get("name", "").lower()
        for item in (dependencies or {}).get("dependencies", [])
    }
    database_libraries = {
        "django",
        "prisma",
        "psycopg",
        "psycopg2",
        "mysqlclient",
        "sqlalchemy",
        "sqlite",
        "typeorm",
    }
    database_paths.extend(
        f"dependency:{name}"
        for name in sorted(dependency_names & database_libraries)
    )
    infrastructure_names = {
        "compose.yaml",
        "compose.yml",
        "docker-compose.yaml",
        "docker-compose.yml",
        "dockerfile",
    }
    infrastructure_directories = {"helm", "k8s", "kubernetes", "terraform"}
    infrastructure = sorted(
        {
            path.as_posix()
            for path in file_paths
            if path.name.lower() in infrastructure_names
            or any(part.lower() in infrastructure_directories for part in path.parts)
        }
        | {
            path.as_posix()
            for path in directory_paths
            if any(part.lower() in infrastructure_directories for part in path.parts)
        }
    )

    return {
        "source_directories": sorted(source_roots),
        "modules": sorted(set(modules)),
        "layers": {
            name: sorted(paths) for name, paths in sorted(layer_directories.items())
        },
        "route_files": sorted(set(route_files)),
        "configuration_files": configuration_paths,
        "test_directories": sorted(set(test_directories)),
        "database_indicators": sorted(set(database_paths)),
        "infrastructure_indicators": infrastructure,
    }
