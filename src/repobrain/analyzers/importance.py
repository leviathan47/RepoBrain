import re
from collections import Counter
from pathlib import Path
from typing import Iterable

from repobrain.analyzers.entry_points import detect_entry_points
from repobrain.analyzers.source_utils import SOURCE_SUFFIXES, read_source_file


_PYTHON_IMPORT = re.compile(
    r"^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))",
    re.MULTILINE,
)
_JS_IMPORT = re.compile(
    r"(?:from\s*|require\s*\()\s*['\"](\.[^'\"]+)['\"]"
)
_RESOLVABLE_SUFFIXES = (".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")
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


def _local_imports(
    root: Path,
    files: list[Path],
) -> Counter[Path]:
    paths = set(files)
    references: Counter[Path] = Counter()
    module_targets: dict[str, Path] = {}
    # Modules importable from a src/ root, with the project directory holding it.
    src_targets: dict[str, list[tuple[Path, Path]]] = {}
    for path in files:
        if path.suffix.lower() == ".py":
            module_paths = [path.with_suffix("")]
            if path.name == "__init__.py":
                module_paths.append(path.parent)
            for module_path in module_paths:
                parts = module_path.parts
                module_targets[".".join(parts)] = path
                for index, part in enumerate(parts[:-1]):
                    if part == "src":
                        src_targets.setdefault(".".join(parts[index + 1 :]), []).append(
                            (Path(*parts[:index]), path)
                        )

    def resolve_src_module(name: str, importer: Path) -> Path | None:
        candidates = src_targets.get(name, [])
        own_project = [
            candidate for candidate in candidates if candidate[0] in importer.parents
        ]
        if own_project:
            return max(own_project, key=lambda item: len(item[0].parts))[1]
        # Without a shared project, only an unambiguous name is safe to count.
        return candidates[0][1] if len(candidates) == 1 else None

    def resolve_python_module(name: str, importer: Path) -> Path | None:
        module = name.lstrip(".")
        level = len(name) - len(module)
        if level:
            package = importer.parent.parts
            if level - 1 > len(package):
                return None
            base = Path(*package[: len(package) - level + 1], *module.split("."))
            return next(
                (
                    candidate
                    for candidate in (Path(f"{base}.py"), base / "__init__.py")
                    if candidate in paths
                ),
                None,
            )
        # Fall back to the closest parent package when the module is unknown.
        while module:
            target = module_targets.get(module) or resolve_src_module(module, importer)
            if target:
                return target
            module = module.rpartition(".")[0]
        return None

    def resolve_candidate(candidate: Path) -> Path | None:
        for suffix in ("", *_RESOLVABLE_SUFFIXES):
            with_suffix = candidate if not suffix else Path(f"{candidate}{suffix}")
            if with_suffix in paths:
                return with_suffix
        for suffix in _RESOLVABLE_SUFFIXES:
            index_file = candidate / f"index{suffix}"
            if index_file in paths:
                return index_file
        return None

    for importer in files:
        content = read_source_file(root, importer)
        if content is None:
            continue
        imported_paths = set()
        if importer.suffix.lower() == ".py":
            for module in _PYTHON_IMPORT.findall(content):
                name = next((part for part in module if part), "")
                target = resolve_python_module(name, importer)
                if target:
                    imported_paths.add(target)
        elif importer.suffix.lower() in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}:
            for specifier in _JS_IMPORT.findall(content):
                target = resolve_candidate(importer.parent / specifier)
                if target:
                    imported_paths.add(target)
        for target in imported_paths:
            if target != importer:
                references[target] += 1
    return references


def score_important_files(
    root: Path,
    files: Iterable[Path],
    entry_points: list[dict] | None = None,
    manifest_files: Iterable[Path] = (),
    configuration_files: Iterable[Path] = (),
    max_files: int = 25,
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
    references = _local_imports(
        root,
        [path for path in file_paths if path.suffix.lower() in SOURCE_SUFFIXES],
    )

    scored = []
    for path in file_paths:
        score = 0
        reasons = []
        if path.as_posix() in entry_scores:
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
        key=lambda item: (-item["score"], item["path"]),
    )[:max_files]
