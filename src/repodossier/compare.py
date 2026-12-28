"""Compare two JSON reports written by ``repodossier analyze``."""

import json
from pathlib import Path


def load_report(path: Path) -> dict:
    try:
        report = json.loads(Path(path).read_text(encoding="utf-8"))
        report["project"]["name"], report["files"], report["dependencies"]["dependencies"]
    except (json.JSONDecodeError, UnicodeDecodeError, KeyError, TypeError) as error:
        raise ValueError(f"{path} is not a RepoDossier JSON report") from error
    return report


def compare_reports(old: dict, new: dict) -> dict:
    def frameworks(report: dict) -> set[str]:
        return {item["name"] for item in report["dependencies"]["frameworks"]}

    def entries(report: dict) -> set[str]:
        return {item["path"] for item in report["entry_points"] if not item.get("auxiliary")}

    changes = {}
    for label, read in (
        ("frameworks", frameworks), ("entry points", entries), ("files", lambda report: set(report["files"])),
    ):
        before, after = read(old), read(new)
        changes[f"New {label}"] = sorted(after - before)
        changes[f"Removed {label}"] = sorted(before - after)
    return {
        "schema_version": "1.0",
        "project": new["project"]["name"],
        "figures": [
            ["Files", len(old["files"]), len(new["files"])],
            ["Dependencies", old["dependencies"]["total_dependencies"], new["dependencies"]["total_dependencies"]],
            ["Local imports followed", _coverage(old), _coverage(new)],
        ],
        "changes": changes,
        "dependency_changes": dependency_changes(_dependencies(old), _dependencies(new)),
    }


def dependency_changes(before: dict[tuple, str], after: dict[tuple, str]) -> list[dict]:
    """Compare maps from (manifest, package) to version."""
    return [
        {
            "file": key[0], "package": key[1],
            "change": "added" if key not in before else "removed" if key not in after else "version changed",
            "before": before.get(key), "after": after.get(key),
        }
        for key in sorted(before.keys() | after.keys())
        if key not in before or key not in after or before[key] != after[key]
    ]


def _dependencies(report: dict) -> dict[tuple, str]:
    return {(item["source"], item["name"]): item["version"] for item in report["dependencies"]["dependencies"]}


def _coverage(report: dict) -> float | None:
    # Reports from version 0.1.0 do not have this figure.
    coverage = report.get("import_analysis", {}).get("coverage")
    return None if coverage is None else float(coverage)
