"""Measure accuracy and speed on pinned public repositories.

Usage: python benchmarks/run.py CACHE_DIRECTORY

Downloads the repositories in entry_points.json with git on first use, so this
script needs a network connection. RepoDossier itself does not.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

from repodossier.core.analyzer import analyze_repository
from repodossier.generators.reports import render_context


def checkout(cache: Path, repository: str, commit: str) -> Path:
    path = cache / repository.replace("/", "--")
    if not (path / ".git").exists():
        path.mkdir(parents=True, exist_ok=True)
        url = f"https://github.com/{repository}"
        for command in (
            ["init", "-q"],
            ["fetch", "-q", "--depth", "1", url, commit],
            ["checkout", "-q", "FETCH_HEAD"],
        ):
            subprocess.run(["git", "-C", str(path), *command], check=True)
    head = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if head != commit:
        raise SystemExit(f"{path} is at {head}, expected {commit}")
    return path


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    labels = json.loads(
        Path(__file__).with_name("entry_points.json").read_text(encoding="utf-8")
    )
    totals = {"correct": 0, "reported": 0, "expected": 0}
    for item in labels["repositories"]:
        path = checkout(Path(sys.argv[1]), item["repository"], item["commit"])
        started = time.perf_counter()
        report = analyze_repository(path)
        seconds = time.perf_counter() - started
        expected = set(item["entry_points"])
        reported = {
            entry["path"]
            for entry in report["entry_points"]
            if not entry.get("auxiliary")
        } - set(item["ignored"])
        correct = expected & reported
        totals["correct"] += len(correct)
        totals["reported"] += len(reported)
        totals["expected"] += len(expected)
        context = render_context(report)
        imports = report.get("import_analysis", {})
        print(f"\n{item['repository']}: {len(report['files'])} files, {seconds:.1f} s")
        print(f"  entry points: {len(correct)} correct, {len(reported)} reported, {len(expected)} expected")
        print(f"  missed: {sorted(expected - reported)}")
        print(f"  extra: {sorted(reported - expected)}")
        print(f"  local imports followed: {imports.get('resolved')} of {imports.get('local_imports')}")
        print(f"  context keeps entry points and start here: {'## Entry points' in context and '## Start here' in context}")
    print(
        f"\nPrecision {totals['correct'] / max(totals['reported'], 1):.0%}, "
        f"recall {totals['correct'] / max(totals['expected'], 1):.0%} "
        f"({totals['correct']} correct, {totals['reported']} reported, "
        f"{totals['expected']} expected)"
    )


if __name__ == "__main__":
    main()
