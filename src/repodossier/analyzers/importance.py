from collections import Counter
from pathlib import Path
from typing import Iterable

from repodossier.analyzers.entry_points import detect_entry_points
from repodossier.analyzers.source_utils import SOURCE_SUFFIXES, is_auxiliary_path
from repodossier.graph.imports import ImportGraph, build_import_graph


IMPORTANCE_SCORING_MODEL = {
    "entry_point": 35,
    "dependency_manifest": 20,
    "configuration_file": 15,
    "source_file": 10,
    "imported_by_each_source_file": 5,
    "import_reference_cap": 20,
    "conventional_source_directory": 5,
    "project_overview_documentation": 5,
    "maximum": 100,
}


def score_important_files(
    root: Path,
    files: Iterable[Path],
    entry_points: list[dict] | None = None,
    manifest_files: Iterable[Path] = (),
    configuration_files: Iterable[Path] = (),
    max_files: int = 25,
    import_graph: ImportGraph | None = None,
) -> list[dict]:
    root = Path(root).resolve()
    file_paths = sorted({Path(path) for path in files})
    if max_files <= 0:
        raise ValueError("max_files must be greater than zero")
    if entry_points is None:
        entry_points = detect_entry_points(root, file_paths)

    entry_scores = {item["path"]: item["confidence"] for item in entry_points}
    manifest_set = {Path(path) for path in manifest_files}
    config_set = {Path(path) for path in configuration_files}
    if import_graph is None:
        import_graph = build_import_graph(root, file_paths)
    references = Counter(
        edge.target
        for edge in import_graph.edges
        if edge.target.suffix.lower() in SOURCE_SUFFIXES
    )

    scored = []
    for path in file_paths:
        score = 0
        reasons = []
        # Starting a fixture or example says little about the application itself.
        if path.as_posix() in entry_scores and not is_auxiliary_path(path):
            score += IMPORTANCE_SCORING_MODEL["entry_point"]
            reasons.append("Likely application entry point")
        if path in manifest_set:
            score += IMPORTANCE_SCORING_MODEL["dependency_manifest"]
            reasons.append("Dependency manifest")
        elif path in config_set:
            score += IMPORTANCE_SCORING_MODEL["configuration_file"]
            reasons.append("Project configuration")
        if path.suffix.lower() in SOURCE_SUFFIXES:
            score += IMPORTANCE_SCORING_MODEL["source_file"]
            reasons.append("Analyzable source file")
        reference_count = references.get(path, 0)
        if reference_count:
            centrality_points = min(
                IMPORTANCE_SCORING_MODEL["import_reference_cap"],
                reference_count
                * IMPORTANCE_SCORING_MODEL["imported_by_each_source_file"],
            )
            score += centrality_points
            reasons.append(f"Referenced by {reference_count} analyzed source file(s)")
        if len(path.parts) > 1 and path.parts[0].lower() in {
            "src",
            "app",
            "lib",
            "cmd",
            "internal",
            "pkg",
        }:
            score += IMPORTANCE_SCORING_MODEL["conventional_source_directory"]
            reasons.append("Located in a conventional source directory")
        if path.name.lower() in {"readme.md", "readme.rst"}:
            score += IMPORTANCE_SCORING_MODEL["project_overview_documentation"]
            reasons.append("Project overview documentation")
        score = min(score, IMPORTANCE_SCORING_MODEL["maximum"])
        if reasons:
            scored.append(
                {
                    "path": path.as_posix(),
                    "score": score,
                    "reasons": reasons,
                    "referenced_by_count": reference_count,
                }
            )

    return sorted(
        scored,
        key=lambda item: (
            -item["score"],
            is_auxiliary_path(Path(item["path"])),
            -item["referenced_by_count"],
            item["path"],
        ),
    )[:max_files]
