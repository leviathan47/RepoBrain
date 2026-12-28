"""Markdown for change reports and scan comparisons."""

from repodossier.generators.reports import _code


_LIMIT = 20


def render_impact(report: dict) -> str:
    changed = report["changed_files"]
    lines = [
        "# Change report", "",
        f"Compared with {_code(report['base'])} at {_code(report['base_commit'][:10])}: "
        f"{_count(len(changed), 'file')} changed.",
    ]
    if not changed:
        return "\n".join([*lines, *_section("Not known", report["unknowns"])]) + "\n"

    broken = [
        f"{_code(item['path'])}, line {item['line']}, still imports {_code(item['imports'])}"
        + (f", which Git reports as moved to {_code(item['moved_to'])}" if item["moved_to"] else ", which was deleted")
        for item in report["broken_imports"]
    ]
    lines += _section("Broken imports", broken)
    lines += _section(
        "Tests to run first", [f"{_code(item['path'])} ({item['reason']})" for item in report["tests"]]
    )
    lines += _section(
        "No linked test was found for", [_code(path) for path in report["changed_without_linked_test"]],
        "Another test may still cover these files.",
    )
    lines += _section("Entry points that can be affected", [_code(p) for p in report["affected_entry_points"]])
    direct = [item for item in report["affected_files"] if item["distance"] == 1]
    further = len(report["affected_files"]) - len(direct)
    lines += _section(
        "Files that import the changed code",
        [f"{_code(i['path'])}, line {i['because'][0]['line']}, imports {_code(i['because'][0]['imports'])}" for i in direct],
        f"{_count(further, 'more file')} may be affected through them." if further else "",
    )
    lines += _section("Dependency changes", [_dependency(item) for item in report["dependency_changes"]])
    lines += _section(
        "Often changed together, but not changed here",
        [
            f"{_code(item['path'])} changed in {item['shared_commits']} of the {item['commits']} "
            f"commits that touched {_code(item['with'])}"
            for item in report["often_changed_together"]
        ],
    )
    lines += _section("Not known", report["unknowns"])
    lines += ["", "Links come from imports in the files. They show what can be affected, not what is wrong."]
    return "\n".join(lines) + "\n"


def render_comparison(result: dict) -> str:
    lines = [
        f"# What changed in {_code(result['project'])}", "",
        "| | Before | After |", "| --- | ---: | ---: |",
        *(f"| {name} | {_value(before)} | {_value(after)} |" for name, before, after in result["figures"]),
    ]
    for title, items in result["changes"].items():
        lines += _section(title, [_code(item) for item in items])
    lines += _section("Dependency changes", [_dependency(item) for item in result["dependency_changes"]])
    if not any(result["changes"].values()) and not result["dependency_changes"]:
        lines += ["", "No difference in files, entry points, frameworks or dependencies."]
    return "\n".join(lines) + "\n"


def _dependency(item: dict) -> str:
    where = f"in {_code(item['file'])}"
    if item["change"] == "version changed":
        return f"{_code(item['package'])} went from {_code(item['before'])} to {_code(item['after'])} {where}"
    return f"{_code(item['package'])} {item['change']} {where}"


def _section(title: str, items: list[str], note: str = "") -> list[str]:
    if not items and not note:
        return []
    lines = ["", f"## {title}", "", *(f"- {item}" for item in items[:_LIMIT])]
    if len(items) > _LIMIT:
        lines.append(f"- {len(items) - _LIMIT:,} more (use `--format json` to see all)")
    if note:
        lines += ["", note] if items else [note]
    return lines


def _count(number: int, noun: str) -> str:
    return f"{number:,} {noun}{'' if number == 1 else 's'}"


def _value(value: object) -> str:
    return "Unknown" if value is None else f"{value:.0%}" if isinstance(value, float) else f"{value:,}"
