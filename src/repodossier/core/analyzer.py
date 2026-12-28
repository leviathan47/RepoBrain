from pathlib import Path

from repodossier.analyzers.architecture import analyze_architecture
from repodossier.analyzers.dependencies import detect_dependencies
from repodossier.analyzers.entry_points import (
    detect_entry_points,
    detect_package_exports,
)
from repodossier.analyzers.importance import score_important_files
from repodossier.analyzers.importance import IMPORTANCE_SCORING_MODEL
from repodossier.analyzers.languages import detect_languages
from repodossier.analyzers.source_utils import is_auxiliary_path
from repodossier.core.config import AnalysisConfig
from repodossier.core.privacy import sanitize_metadata
from repodossier.core.scanner import scan_repository_details
from repodossier.graph.imports import build_import_graph


def _project_summary(name: str, languages: dict, dependencies: dict) -> str:
    name = sanitize_metadata(name)
    language_names = [
        item["language"] for item in languages.get("languages", [])[:3]
    ]
    frameworks = [
        item["name"]
        for item in dependencies.get("frameworks", [])
        if not all(is_auxiliary_path(Path(source)) for source in item["detected_from"])
    ]
    if frameworks:
        technology = ", ".join(frameworks[:3])
        prefix = f"Likely a {technology} application"
    elif language_names:
        prefix = f"A repository primarily using {', '.join(language_names)}"
    else:
        prefix = "A repository with no recognized programming-language files"
    return (
        f"{name}: {prefix}. The application's specific purpose was not inferred "
        "from filenames or dependencies alone."
    )


def _structure_entries(
    directories: list[Path],
    files: list[Path],
    max_entries: int,
) -> dict:
    entries = [
        {"path": path.as_posix(), "type": "directory"}
        for path in directories
    ]
    entries.extend(
        {"path": path.as_posix(), "type": "file"}
        for path in files
    )
    entries.sort(key=lambda item: (item["path"].lower(), item["type"]))
    return {
        "entries": entries[:max_entries],
        "total_entries": len(entries),
        "truncated": len(entries) > max_entries,
    }


def _sanitize_report_item(value: object) -> object:
    if isinstance(value, str):
        return sanitize_metadata(value)
    if isinstance(value, list):
        return [_sanitize_report_item(item) for item in value]
    if isinstance(value, dict):
        return _sanitize_report_values(value)
    return value


def _sanitize_report_values(value: dict) -> dict:
    return {
        key: _sanitize_report_item(item)
        for key, item in value.items()
    }


def analyze_repository(
    root: Path,
    config: AnalysisConfig | None = None,
) -> dict:
    root = Path(root).expanduser().resolve()
    config = config or AnalysisConfig()
    scan = scan_repository_details(
        root,
        max_file_size=config.max_file_size,
        exclude=config.exclude,
    )
    languages = detect_languages(scan.files)
    dependencies = detect_dependencies(
        root,
        max_file_size=config.max_file_size,
        manifest_files=scan.manifest_files,
    )
    entry_points = detect_entry_points(
        root,
        scan.files,
        max_file_size=config.max_file_size,
    )
    architecture = analyze_architecture(
        root,
        scan.files,
        scan.directories,
        scan.configuration_files,
        dependencies,
    )
    import_graph = build_import_graph(root, scan.files)
    important_files = score_important_files(
        root,
        scan.files,
        entry_points,
        scan.manifest_files,
        scan.configuration_files,
        max_files=config.max_important_files,
        import_graph=import_graph,
    )
    report = {
        "schema_version": "1.1",
        "project": {
            "name": root.name or "repository",
            "summary": _project_summary(root.name or "repository", languages, dependencies),
        },
        "summary": {
            "files_scanned": len(scan.files),
            "directories_found": len(scan.directories),
            "secret_files_excluded": len(scan.excluded_secret_files),
            "large_files_skipped": len(scan.skipped_large_files),
            "inaccessible_paths": len(scan.inaccessible_paths),
            "symlinks_skipped": len(scan.skipped_symlinks),
        },
        "files": [path.as_posix() for path in scan.files],
        "directories": [path.as_posix() for path in scan.directories],
        "manifest_files": [path.as_posix() for path in scan.manifest_files],
        "configuration_files": [
            path.as_posix() for path in scan.configuration_files
        ],
        "languages": languages,
        "dependencies": dependencies,
        "entry_points": entry_points,
        "package_exports": detect_package_exports(root, scan.files),
        "import_analysis": import_graph.summary(),
        "excluded_paths": {
            "secret_like": [path.as_posix() for path in scan.excluded_secret_files],
            "secret_like_directories": [path.as_posix() for path in scan.excluded_secret_directories],
            "oversized": [path.as_posix() for path in scan.skipped_large_files],
        },
        "architecture": architecture,
        "important_files": important_files,
        "importance_scoring": IMPORTANCE_SCORING_MODEL,
        "project_structure": _structure_entries(
            scan.directories,
            scan.files,
            config.max_tree_entries,
        ),
    }
    return _sanitize_report_values(report)
