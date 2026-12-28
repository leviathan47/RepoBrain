"""Replay past commits to see whether `repodossier impact` lists the tests that changed.

Usage: python benchmarks/tests_found.py CLONE [CLONE ...]

Each clone needs its full history. For every commit that modified both source and
test files, the tool sees only the source files, in the state before the commit.
Tests can change for reasons that no import shows, so 100% is not expected.
"""

import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from repodossier.core.scanner import scan_repository_details
from repodossier.gitio import GitRepository
from repodossier.graph.imports import build_import_graph
from repodossier.impact import _LINKED_SUFFIXES, is_test_file, read_shared_history, select_tests, trace_dependents


COMMITS = 50


def _git(clone: str, *arguments: str) -> str:
    return subprocess.run(
        ["git", "-C", clone, *arguments], capture_output=True, check=True, text=True, encoding="utf-8",
    ).stdout


def find_commits(clone: str) -> list[tuple]:
    log = _git(clone, "log", "--no-merges", "--no-renames", "--name-status", "--format=%x1e%H", "-n", "4000")
    found = []
    for record in log.split("\x1e")[1:]:
        commit, *lines = record.strip().splitlines()
        names = [line.split("\t")[1] for line in lines if line.startswith("M\t")]
        paths = [Path(name) for name in names if Path(name).suffix in _LINKED_SUFFIXES]
        tests = [path for path in paths if is_test_file(path)]
        sources = [path for path in paths if not is_test_file(path)]
        if tests and sources and len(lines) <= 30:
            found.append((clone, commit, sources, tests))
    return found[:COMMITS]


def replay(job: tuple) -> dict | None:
    clone, commit, sources, tests = job
    with tempfile.TemporaryDirectory() as folder:
        archive = Path(folder) / "before.tar"
        _git(clone, "archive", "--output", str(archive), f"{commit}^")
        root = Path(folder) / "tree"
        root.mkdir()
        subprocess.run(["tar", "-xf", str(archive), "-C", str(root)], check=True)
        files = scan_repository_details(root).files
        sources = [path for path in sources if path in files]
        expected = {path.as_posix() for path in tests if path in files}
        if not sources or not expected:
            return None
        affected = trace_dependents(build_import_graph(root, files), sources, 4)
        parent = _git(clone, "rev-parse", f"{commit}^").strip()
        shared, _, _ = read_shared_history(GitRepository(Path(clone)), parent, {p.as_posix() for p in sources})
        listed = [item["path"] for item in select_tests(files, sources, affected, shared)[0]]
        by_name = {item["path"] for item in select_tests(files, sources, [])[0]}
    return {
        "expected": len(expected), "listed": len(expected & set(listed)),
        "first 10": len(expected & set(listed[:10])), "first 20": len(expected & set(listed[:20])),
        "by name only": len(expected & by_name),
    }


def main() -> None:
    clones = sys.argv[1:] or sys.exit(__doc__)
    for clone in clones:
        with ProcessPoolExecutor(4) as pool:
            results = [item for item in pool.map(replay, find_commits(clone)) if item]
        total = sum(item["expected"] for item in results)
        print(f"{Path(clone).name}: {len(results)} commits, {total} changed tests")
        for key in ("listed", "first 10", "first 20", "by name only"):
            print(f"  {key}: {sum(item[key] for item in results) / max(total, 1):.0%}")


if __name__ == "__main__":
    main()
