import json
from pathlib import Path


def _code(value: str) -> str:
    clean = str(value).replace("`", "'").replace("\r", " ").replace("\n", " ")
    return f"`{clean}`"


def _list_or_empty(values: list[str]) -> str:
    return "\n".join(f"- {_code(value)}" for value in values) or "- None detected"


def _capped(lines: list[str], budget: int) -> list[str]:
    """Keep whole lines within a character budget and say how many were left out."""
    kept, used = [], 0
    for index, line in enumerate(lines):
        used += len(line) + 1
        if kept and used > budget:
            return [*kept, f"- {len(lines) - index} more in the full report"]
        kept.append(line)
    return kept


def _import_coverage(report: dict) -> list[str]:
    analysis = report["import_analysis"]
    if not analysis["local_imports"]:
        return ["- No local Python, JavaScript or TypeScript imports were found."]
    lines = [
        f"- Followed {analysis['resolved']} of {analysis['local_imports']} local "
        f"imports ({analysis['coverage']:.0%}); the rest could not be matched to a file."
    ]
    lines.extend(
        f"- Not matched: {_code(item['import'])} "
        f"({_code(item['path'])}, line {item['line']})"
        for item in analysis["unresolved_examples"][:5]
    )
    return lines


def _excluded_files(report: dict) -> list[str]:
    lines = []
    for label, key in (
        ("Secret-like name", "secret_like"),
        ("Folder with a secret-like name", "secret_like_directories"),
        ("Too large", "oversized"),
    ):
        paths = report["excluded_paths"][key]
        lines.extend(f"- {label}: {_code(path)}" for path in paths[:10])
        if len(paths) > 10:
            lines.append(f"- {label}: {len(paths) - 10} more in the JSON report")
    return lines or ["- None"]


def render_project_structure(report: dict) -> str:
    structure = report["project_structure"]
    lines = [f"# Project structure: {_code(report['project']['name'])}", ""]
    if not structure["entries"]:
        lines.append("No scannable files or directories were found.")
    else:
        for entry in structure["entries"]:
            marker = "/" if entry["type"] == "directory" else ""
            depth = len(Path(entry["path"]).parts) - 1
            lines.append(f"{'  ' * depth}- {_code(entry['path'] + marker)}")
    if structure["truncated"]:
        lines.extend(
            [
                "",
                (
                    f"Showing {len(structure['entries'])} of "
                    f"{structure['total_entries']} entries."
                ),
            ]
        )
    return "\n".join(lines) + "\n"


def render_important_files(report: dict) -> str:
    lines = ["# Important files", ""]
    if not report["important_files"]:
        lines.append("No files received a positive importance score.")
    for item in report["important_files"]:
        lines.append(f"- {_code(item['path'])} — **{item['score']}/100**")
        for reason in item["reasons"]:
            lines.append(f"  - {reason}")
    return "\n".join(lines) + "\n"


def render_dependencies(report: dict) -> str:
    dependencies = report["dependencies"]
    lines = ["# Dependencies and frameworks", ""]
    lines.append(
        f"Detected {len(dependencies['manifests'])} manifest(s) and "
        f"{dependencies['total_dependencies']} direct dependency entries."
    )
    lines.extend(
        f"- {_code(item['file'])}: {item['dependency_count']} "
        f"{item['ecosystem']} dependencies"
        for item in dependencies["manifests"]
    )
    if not dependencies["manifests"]:
        lines.append("- No supported dependency manifests detected.")
    for heading, key in (("Frameworks", "frameworks"), ("Major libraries", "libraries")):
        lines.extend(["", f"## {heading}"])
        if dependencies.get(key):
            for item in dependencies[key]:
                sources = ", ".join(item["detected_from"])
                lines.append(f"- **{item['name']}** (from {_code(sources)})")
        else:
            lines.append("- None detected")
    lines.extend(["", "## Direct dependencies"])
    if dependencies["dependencies"]:
        for item in dependencies["dependencies"]:
            version = f" {item['version']}" if item["version"] else ""
            lines.append(
                f"- {_code(item['name'])}{_code(version)} "
                f"({item['ecosystem']}, {_code(item['source'])})"
            )
    else:
        lines.append("- None detected")
    return "\n".join(lines) + "\n"


def render_markdown_report(report: dict) -> str:
    project = report["project"]
    summary = report["summary"]
    languages = report["languages"]["languages"]
    architecture = report["architecture"]
    lines = [
        f"# RepoDossier report: {_code(project['name'])}",
        "",
        project["summary"],
        "",
        "## Overview",
        "",
        f"- Files scanned: {summary['files_scanned']}",
        f"- Directories found: {summary['directories_found']}",
        f"- Secret-like files excluded from analysis: {summary['secret_files_excluded']}",
        f"- Oversized files skipped: {summary['large_files_skipped']}",
        f"- Inaccessible paths: {summary['inaccessible_paths']}",
        f"- Symlinks skipped: {summary['symlinks_skipped']}",
        "",
        "## Languages",
        "",
    ]
    if languages:
        lines.extend(
            f"- {item['language']}: {item['files']} file(s) "
            f"({item['percentage']}%)"
            for item in languages
        )
    else:
        lines.append("- None detected")
    lines.extend(
        [
            "",
            "## Entry points",
            "",
        ]
    )
    if report["entry_points"]:
        for item in report["entry_points"]:
            evidence = "; ".join(item["evidence"])
            lines.append(
                f"- {_code(item['path'])} — {item['confidence']:.0%} confidence "
                f"({evidence})"
            )
    else:
        lines.append("- No likely entry points detected.")
    lines.extend(
        [
            "",
            "## Dependencies and frameworks",
            "",
            (
                f"- Manifests: {len(report['dependencies']['manifests'])}; "
                f"dependency entries: {report['dependencies']['total_dependencies']}"
            ),
            (
                "- Frameworks: "
                + (
                    ", ".join(
                        item["name"] for item in report["dependencies"]["frameworks"]
                    )
                    or "none detected"
                )
            ),
            (
                "- Major libraries: "
                + (
                    ", ".join(
                        item["name"] for item in report["dependencies"].get("libraries", [])
                    )
                    or "none detected"
                )
            ),
            "",
            "## Architecture signals",
            "",
        ]
    )
    lines.extend(
        [
            f"- Source directories: {_list_or_empty(architecture['source_directories'])}",
            f"- Modules: {_list_or_empty(architecture['modules'])}",
            (
                "- Layers: "
                + (
                    ", ".join(architecture["layers"])
                    or "none detected"
                )
            ),
            f"- Test directories: {_list_or_empty(architecture['test_directories'])}",
            f"- Route files: {_list_or_empty(architecture['route_files'])}",
            f"- Configuration files: {_list_or_empty(architecture['configuration_files'])}",
            f"- Database indicators: {_list_or_empty(architecture['database_indicators'])}",
            f"- Infrastructure indicators: {_list_or_empty(architecture['infrastructure_indicators'])}",
            "",
            "## Important files",
            "",
        ]
    )
    if report["important_files"]:
        for item in report["important_files"]:
            reasons = "; ".join(item["reasons"])
            lines.append(
                f"- {_code(item['path'])} — **{item['score']}/100**: {reasons}"
            )
    else:
        lines.append("- None scored.")
    model = report["importance_scoring"]
    lines.extend(
        [
            "",
            "Scoring is deterministic: entry points +{entry_point}, manifests "
            "+{dependency_manifest}, configuration +{configuration_file}, source "
            "+{source_file}, import references +{imported_by_each_source_file} each "
            "(capped at {import_reference_cap}, then ordered by references), conventional source directories "
            "+{conventional_source_directory}, and project overview documents "
            "+{project_overview_documentation}; scores cap at {maximum}.".format(**model),
        ]
    )
    lines.extend(
        [
            "",
            "## Import coverage",
            "",
            *_import_coverage(report),
            "",
            "## Files not analyzed",
            "",
            *_excluded_files(report),
            "",
            "## Privacy and scope",
            "",
            "Analysis runs locally. RepoDossier did not execute project code or upload source files. "
            "Likely secret files, oversized files, and symlinks were excluded. "
            "Architecture and entry-point findings are static heuristics, not a complete "
            "understanding of runtime behavior.",
            "",
        ]
    )
    return "\n".join(lines)


def render_context(report: dict, max_chars: int = 12_000) -> str:
    project = report["project"]
    languages = [
        item["language"] for item in report["languages"]["languages"]
    ]
    dependencies = report["dependencies"]
    frameworks = [item["name"] for item in dependencies["frameworks"]]
    libraries = [item["name"] for item in dependencies.get("libraries", [])]
    architecture = report["architecture"]
    lines = [
        f"# Coding-agent context: {_code(project['name'])}",
        "",
        "## Project purpose",
        "",
        project["summary"],
        "",
        "## Technologies",
        "",
        f"- Languages: {', '.join(languages) if languages else 'not detected'}",
        f"- Frameworks: {', '.join(frameworks) if frameworks else 'not detected'}",
        f"- Major libraries: {', '.join(libraries) if libraries else 'not detected'}",
        "",
        "## Important directories",
        "",
        _list_or_empty(architecture["source_directories"]),
        "",
        "## Architecture",
        "",
        f"- Layers: {', '.join(architecture['layers']) or 'not detected'}",
        f"- Route files: {', '.join(architecture['route_files']) or 'not detected'}",
        f"- Test directories: {', '.join(architecture['test_directories']) or 'not detected'}",
        f"- Configuration: {', '.join(architecture['configuration_files']) or 'not detected'}",
        f"- Database signals: {', '.join(architecture['database_indicators']) or 'not detected'}",
        f"- Infrastructure signals: {', '.join(architecture['infrastructure_indicators']) or 'not detected'}",
        "",
        "## Entry points",
        "",
    ]
    if report["entry_points"]:
        lines.extend(
            f"- {_code(item['path'])} ({item['confidence']:.0%}): "
            f"{'; '.join(item['evidence'])}"
            for item in report["entry_points"]
        )
    else:
        lines.append("- No likely entry points found; inspect the project scripts and startup documentation.")
    lines.extend(["", "## Start here", ""])
    if report["important_files"]:
        lines.extend(
            f"- {_code(item['path'])}: {', '.join(item['reasons'])}"
            for item in report["important_files"][:10]
        )
    else:
        lines.append("- Begin with the top-level project documentation and dependency manifests.")
    lines.extend(
        [
            "",
            "Only static structural evidence is summarized here. No source-file contents "
            "were copied into this context, and inferred project purpose may be incomplete.",
            "",
        ]
    )
    context = "\n".join(lines)
    if len(context) > max_chars:
        context = _short_context(report, max_chars)
    if len(context) > max_chars:
        marker = "\n\n[Context truncated to the configured character limit.]\n"
        return context[: max(0, max_chars - len(marker))] + marker[:max_chars]
    return context


def _short_context(report: dict, max_chars: int) -> str:
    """Put what a reader needs first, and shorten the long lists instead of cutting."""
    project = report["project"]
    dependencies = report["dependencies"]
    architecture = report["architecture"]

    def names(items: list[dict], key: str) -> str:
        found = [item[key] for item in items]
        extra = f" and {len(found) - 8} more" if len(found) > 8 else ""
        return (", ".join(found[:8]) or "not detected") + extra

    lines = [
        f"# Coding-agent context: {_code(project['name'])}",
        "",
        project["summary"],
        "",
        f"- Languages: {names(report['languages']['languages'], 'language')}",
        f"- Frameworks: {names(dependencies['frameworks'], 'name')}",
        "",
        "## Entry points",
        "",
    ]
    entries = [
        f"- {_code(item['path'])} ({item['confidence']:.0%}): "
        f"{'; '.join(item['evidence'])}"
        for item in report["entry_points"]
    ]
    lines.extend(_capped(entries, max_chars // 5) or ["- No likely entry points found."])
    lines.extend(["", "## Start here", ""])
    important = [
        f"- {_code(item['path'])}: {', '.join(item['reasons'])}"
        for item in report["important_files"][:10]
    ]
    lines.extend(_capped(important, max_chars // 5) or ["- No files were ranked."])

    closing = [
        "",
        "Only static structural evidence is summarized here, and long lists are "
        "shortened. See repodossier-report.md or repodossier-report.json for the rest.",
        "",
    ]
    sections = [
        ("Important directories", architecture["source_directories"]),
        ("Route files", architecture["route_files"]),
        ("Database signals", architecture["database_indicators"]),
        ("Infrastructure signals", architecture["infrastructure_indicators"]),
        ("Test directories", architecture["test_directories"]),
        ("Configuration", architecture["configuration_files"]),
    ]
    remaining = max_chars - len("\n".join([*lines, *closing]))
    for index, (title, values) in enumerate(sections):
        if not values:
            continue
        # Leave room for the heading, the "more" line and long single entries.
        budget = remaining // (len(sections) - index) - len(title) - 50
        body = _capped([f"- {_code(value)}" for value in values], budget)
        section = ["", f"## {title}", "", *body]
        size = len("\n".join(section)) + 1
        if budget > 0 and size <= remaining:
            lines.extend(section)
            remaining -= size
    return "\n".join([*lines, *closing])


def write_reports(
    report: dict,
    output_dir: Path,
    output_format: str = "both",
    max_context_chars: int = 12_000,
) -> list[Path]:
    if output_format not in {"json", "markdown", "both"}:
        raise ValueError("output_format must be json, markdown, or both")
    if max_context_chars <= 0:
        raise ValueError("max_context_chars must be greater than zero")

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    outputs = {}
    if output_format in {"json", "both"}:
        outputs["repodossier-report.json"] = json.dumps(
            report,
            indent=2,
            ensure_ascii=False,
        ) + "\n"
    if output_format in {"markdown", "both"}:
        outputs["repodossier-report.md"] = render_markdown_report(report) + "\n"
    outputs["repodossier-context.md"] = render_context(report, max_context_chars)
    outputs["project-structure.md"] = render_project_structure(report)
    outputs["important-files.md"] = render_important_files(report)
    outputs["dependencies.md"] = render_dependencies(report)

    written = []
    for filename, content in outputs.items():
        path = output_dir / filename
        path.write_text(content, encoding="utf-8", newline="\n")
        written.append(path)
    return written
