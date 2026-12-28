"""Work out what a change can affect, and show the evidence for each result."""

import re
import tempfile
from collections import Counter, defaultdict, deque
from pathlib import Path

from repodossier.analyzers.dependencies import detect_dependencies
from repodossier.analyzers.entry_points import detect_entry_points
from repodossier.analyzers.source_utils import SOURCE_SUFFIXES, is_auxiliary_path, is_test_name, name_words
from repodossier.compare import dependency_changes
from repodossier.core.config import AnalysisConfig
from repodossier.core.privacy import is_likely_secret_file, sanitize_metadata
from repodossier.core.scanner import scan_repository_details
from repodossier.gitio import GitRepository
from repodossier.graph.imports import ImportGraph, build_import_graph


_STATUSES = {"A": "added", "M": "modified", "D": "deleted", "R": "renamed", "C": "added", "T": "modified"}
_HISTORY_DAYS = 365
_MAX_COMMIT_FILES = 30
_MIN_SHARED_COMMITS = 3
_MIN_SHARED_RATIO = 0.5
_LINKED_SUFFIXES = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}


def is_test_file(path: Path) -> bool:
    return path.suffix.lower() in SOURCE_SUFFIXES and (
        any(is_test_name(part) for part in path.parts[:-1]) or is_test_name(path.stem)
    )


def analyze_impact(
    root: Path,
    base: str = "HEAD",
    config: AnalysisConfig | None = None,
    max_depth: int = 4,
) -> dict:
    """Compare the files on disk with the point where the work left ``base``."""
    root = Path(root).expanduser().resolve()
    config = config or AnalysisConfig()
    if max_depth <= 0:
        raise ValueError("max_depth must be greater than zero")
    repository = GitRepository(root)
    start = repository.merge_base(base)
    scan = scan_repository_details(root, max_file_size=config.max_file_size, exclude=config.exclude)
    files = set(scan.files)

    changed, gone, skipped = [], {}, 0
    for status, name, old_name in repository.changed_files(start):
        path = Path(name)
        if path not in files and status != "D":
            skipped += 1
            continue
        if any(is_likely_secret_file(Path(item)) for item in (name, old_name) if item):
            skipped += 1
            continue
        changed.append({"path": name, "status": _STATUSES.get(status, "modified"), "old_path": old_name})
        if status == "D":
            gone[path] = None
        elif status == "R":
            gone[Path(old_name)] = path
    changed.sort(key=lambda item: item["path"])

    graph = build_import_graph(root, scan.files)
    present = [Path(item["path"]) for item in changed if item["status"] != "deleted"]
    affected = trace_dependents(graph, present, max_depth)
    changed_names = {item["path"] for item in changed}
    shared, commits, history_note = read_shared_history(repository, start, changed_names)
    tests, untested = select_tests(scan.files, present, affected, shared)
    test_paths = {item["path"] for item in tests}
    entry_points = {
        item["path"] for item in detect_entry_points(root, scan.files, max_file_size=config.max_file_size)
        if not item["auxiliary"]
    }
    others = [item for item in affected if item["path"] not in test_paths and not is_test_file(Path(item["path"]))]
    together = _changed_together(shared, commits, files, test_paths)
    unresolved = [item for item in graph.unresolved if item.source.as_posix() in changed_names]
    unread = sorted({
        path.suffix.lower() for path in present
        if path.suffix.lower() in SOURCE_SUFFIXES - _LINKED_SUFFIXES
    })

    unknowns = []
    folders = [path.as_posix() for path in scan.excluded_secret_directories]
    if folders:
        unknowns.append(f"{unread_folders(folders)} Search them yourself for links to the changed files.")
    if skipped:
        unknowns.append(f"{_count(skipped, 'changed file')} not read: ignored, too large or possibly secret.")
    if unresolved:
        unknowns.append(f"{_count(len(unresolved), 'local import')} in the changed files could not be matched to a file.")
    if unread:
        unknowns.append(f"Links between files are not read for {', '.join(unread)} files.")
    if history_note:
        unknowns.append(history_note)
    report = {
        "schema_version": "1.0",
        "base": base,
        "base_commit": start,
        "changed_files": changed,
        "broken_imports": _broken_imports(root, scan.files, gone, graph),
        "affected_files": others,
        "affected_entry_points": sorted(
            {item["path"] for item in others if item["path"] in entry_points}
            | {path.as_posix() for path in present if path.as_posix() in entry_points}
        ),
        "tests": tests,
        "changed_without_linked_test": untested,
        "dependency_changes": _dependency_changes(root, repository, start, changed),
        "often_changed_together": together,
        "unknowns": unknowns,
        "max_depth": max_depth,
    }
    return _clean(report)


def unread_folders(folders: list[str]) -> str:
    """Say which folders were skipped because their name suggests secrets."""
    shown = ", ".join(folders[:5]) + (f" and {len(folders) - 5} more" if len(folders) > 5 else "")
    return f"These folders were not read, because their names suggest passwords or keys: {shown}."


def trace_dependents(graph: ImportGraph, changed: list[Path], max_depth: int) -> list[dict]:
    """Walk imports backwards and keep the shortest chain that explains each file."""
    importers = defaultdict(list)
    for edge in graph.edges:
        importers[edge.target].append(edge)
    origin = dict.fromkeys(changed)
    depth = dict.fromkeys(changed, 0)
    queue = deque(sorted(origin))
    results = []
    while queue:
        current = queue.popleft()
        if depth[current] >= max_depth:
            continue
        for edge in importers[current]:
            if edge.source in depth:
                continue
            depth[edge.source] = depth[current] + 1
            origin[edge.source] = edge
            queue.append(edge.source)
            chain, step = [], edge.source
            while origin[step] is not None:
                link = origin[step]
                chain.append({
                    "path": link.source.as_posix(), "line": link.line, "imports": link.target.as_posix(),
                })
                step = link.target
            results.append({
                "path": edge.source.as_posix(),
                "distance": depth[edge.source],
                # One import is a fact. A longer chain only suggests an effect.
                "status": "verified" if len(chain) == 1 else "inferred",
                "because": chain,
            })
    return sorted(results, key=lambda item: (item["distance"], item["path"]))


def select_tests(
    files: list[Path],
    changed: list[Path],
    affected: list[dict],
    shared: Counter | None = None,
) -> tuple[list[dict], list[str]]:
    """Return tests to run, most relevant first, and changed source files with none.

    ``shared`` counts past commits that touched both a changed file and another file.
    """
    found: dict[str, dict] = {}
    covered = set()

    def add(path: str, score: float, status: str, reason: str) -> None:
        test = found.setdefault(path, {"score": 0.0, "status": "inferred", "reasons": []})
        test["score"] += score
        test["reasons"].append(reason)
        if status == "verified":
            test["status"] = status

    test_files = [path for path in files if is_test_file(path)]
    sources = [
        path for path in changed
        if path.suffix.lower() in SOURCE_SUFFIXES and not is_test_file(path) and not is_auxiliary_path(path)
    ]
    for path in changed:
        if is_test_file(path):
            add(path.as_posix(), 100, "verified", "Changed itself")
    for item in affected:
        if not is_test_file(Path(item["path"])):
            continue
        source = item["because"][-1]["imports"]
        covered.add(source)
        steps = item["distance"]
        add(
            item["path"], 3 / steps, item["status"],
            f"Imports {source}" if steps == 1 else f"Reaches {source} in {steps} steps",
        )
    by_name = defaultdict(list)
    for path in test_files:
        by_name[_tested_name(path)].append(path.as_posix())
    for path in sources:
        # Names such as index or main match unrelated tests.
        if path.stem.lower() in {"index", "main", "app", "utils", "types", "__init__"}:
            continue
        for test in by_name[_tested_name(path)]:
            covered.add(path.as_posix())
            add(test, 5, "inferred", f"Name matches {path.as_posix()}")
    if shared:
        names = {path.as_posix() for path in test_files}
        together: Counter[str] = Counter()
        for (_, other), count in shared.items():
            if other in names:
                together[other] = max(together[other], count)
        for test, count in together.items():
            if count >= (2 if test in found else _MIN_SHARED_COMMITS):
                add(test, min(count, 10), "inferred", f"Changed together in {_count(count, 'past commit')}")
    tests = [
        {"path": path, "status": item["status"], "reason": "; ".join(item["reasons"])}
        for path, item in sorted(found.items(), key=lambda pair: (-pair[1]["score"], pair[0]))
    ]
    return tests, sorted(path.as_posix() for path in sources if path.as_posix() not in covered)


def _tested_name(path: Path) -> tuple[str, str]:
    stem = re.sub(r"(^test[_-])|([._-](test|spec|tests|e2e|test-d)$)", "", path.stem, flags=re.IGNORECASE)
    family = "js" if path.suffix.lower() in _LINKED_SUFFIXES - {".py"} else path.suffix.lower()
    return family, "".join(sorted(name_words(stem))) or stem.lower()


def _broken_imports(root: Path, files: list[Path], gone: dict, graph: ImportGraph) -> list[dict]:
    """Return imports that no longer resolve but did before a file went away."""
    if not gone or not graph.unresolved:
        return []
    specifiers = {(item.source, item.line): item.specifier for item in graph.unresolved}
    before = build_import_graph(root, files, missing=gone, only={item.source for item in graph.unresolved})
    # The graph keeps one link for each pair of files, so find the other lines by their text.
    targets = {
        (edge.source, specifiers[edge.source, edge.line]): edge.target
        for edge in before.edges
        if edge.target in gone and (edge.source, edge.line) in specifiers
    }
    broken = []
    for item in graph.unresolved:
        target = targets.get((item.source, item.specifier))
        if target:
            broken.append({
                "path": item.source.as_posix(), "line": item.line, "imports": target.as_posix(),
                "moved_to": gone[target].as_posix() if gone[target] else None, "status": "verified",
            })
    return broken


def _dependency_changes(root: Path, repository: GitRepository, start: str, changed: list[dict]) -> list[dict]:
    names = sorted({Path(name) for item in changed for name in (item["path"], item["old_path"]) if name})

    def read(folder: Path, paths: list[Path]) -> dict:
        found = detect_dependencies(folder, manifest_files=paths)["dependencies"]
        return {(item["source"], item["name"]): item["version"] for item in found}

    names = [path for path in names if _is_manifest(path)]
    after = read(root, names)
    with tempfile.TemporaryDirectory() as folder:
        old_files = []
        for path in names:
            content = repository.file_at(start, path.as_posix())
            target = (Path(folder) / path).resolve()
            # The path comes from the repository, so keep it inside the folder.
            if (
                content is not None and len(content) <= 1_000_000
                and target.is_relative_to(Path(folder).resolve())
            ):
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
                old_files.append(path)
        before = read(Path(folder), old_files)
    return dependency_changes(before, after)


def _is_manifest(path: Path) -> bool:
    return path.name in {
        "pyproject.toml", "Pipfile", "package.json", "Cargo.toml", "go.mod", "Gemfile",
        "composer.json", "pom.xml", "build.gradle", "build.gradle.kts",
    } or (path.name.startswith("requirements") and path.suffix == ".txt")


def read_shared_history(
    repository: GitRepository, start: str, changed: set[str]
) -> tuple[Counter, Counter, str | None]:
    """Count commits in the past year that touched a changed file and another file."""
    pairs: Counter[tuple[str, str]] = Counter()
    commits: Counter[str] = Counter()
    if not changed:
        return pairs, commits, None
    if repository.is_shallow():
        return pairs, commits, "Files that usually change together: this copy has only part of its history."
    newest = int(repository.run("show", "-s", "--format=%ct", start))
    log = repository.run(
        "log", "--no-merges", "--no-renames", "--name-only", "-z", "--no-ext-diff", "--no-textconv",
        "--no-show-signature", f"--since=@{newest - _HISTORY_DAYS * 86_400}", "--format=%x1e", start,
    )
    for record in log.split("\x1e")[1:]:
        names = {name.strip("\n") for name in record.split("\0")} - {""}
        # Very large commits say little about which files belong together.
        if len(names) > _MAX_COMMIT_FILES:
            continue
        for name in names & changed:
            commits[name] += 1
            pairs.update((name, other) for other in names - changed)
    return pairs, commits, None


def _changed_together(shared: Counter, commits: Counter, files: set[Path], tests: set[str]) -> list[dict]:
    best: dict[str, dict] = {}
    for (name, other), count in shared.items():
        if (
            count < _MIN_SHARED_COMMITS or count / commits[name] < _MIN_SHARED_RATIO
            or other in tests or Path(other) not in files
        ):
            continue
        if other not in best or count > best[other]["shared_commits"]:
            best[other] = {
                "path": other, "with": name, "shared_commits": count,
                "commits": commits[name], "status": "inferred",
            }
    return sorted(best.values(), key=lambda item: (-item["shared_commits"], item["path"]))


def _count(number: int, noun: str) -> str:
    return f"{number:,} {noun}{'' if number == 1 else 's'}"


def _clean(value: object) -> object:
    if isinstance(value, str):
        return sanitize_metadata(value)
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    return value
