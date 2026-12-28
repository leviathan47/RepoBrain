import json
from pathlib import Path

import pytest

from repodossier.core.analyzer import analyze_repository
from repodossier.core.config import AnalysisConfig
from repodossier.generators.reports import render_context, render_markdown_report, write_reports


def test_analysis_and_reports_are_structured_and_local(tmp_path: Path):
    (tmp_path / "main.py").write_text(
        "if __name__ == '__main__':\n    print('hello')\n",
        encoding="utf-8",
    )
    (tmp_path / ".env").write_text("TOKEN=must-not-appear", encoding="utf-8")
    output = tmp_path / "output"

    report = analyze_repository(tmp_path, AnalysisConfig(exclude=("output/**",)))
    written = write_reports(report, output)
    json_report = json.loads((output / "repodossier-report.json").read_text(encoding="utf-8"))
    context = (output / "repodossier-context.md").read_text(encoding="utf-8")

    assert report["summary"]["secret_files_excluded"] == 1
    assert json_report["entry_points"][0]["path"] == "main.py"
    assert {path.name for path in written} == {
        "repodossier-report.json",
        "repodossier-report.md",
        "repodossier-context.md",
        "project-structure.md",
        "important-files.md",
        "dependencies.md",
    }
    assert "must-not-appear" not in context
    assert str(tmp_path) not in json.dumps(json_report)


def test_context_respects_configured_character_limit():
    report = {
        "project": {"name": "sample", "summary": "A sample project."},
        "languages": {"languages": []},
        "dependencies": {"frameworks": [], "libraries": []},
        "architecture": {
            "source_directories": [],
            "layers": {},
            "route_files": [],
            "test_directories": [],
            "configuration_files": [],
            "database_indicators": [],
            "infrastructure_indicators": [],
        },
        "entry_points": [],
        "important_files": [],
    }

    assert len(render_context(report, max_chars=100)) <= 100


def test_format_selects_main_report_output(tmp_path: Path):
    root = tmp_path / "repo"
    root.mkdir()
    report = analyze_repository(root)

    outputs = write_reports(report, tmp_path / "out", output_format="json")

    assert (tmp_path / "out" / "repodossier-report.json").exists()
    assert not (tmp_path / "out" / "repodossier-report.md").exists()
    assert len(outputs) == 5


def test_reports_do_not_copy_secret_literals_from_source(tmp_path: Path):
    token = "ghp_abcdefghijklmnopqrstuvwxyz1234"
    (tmp_path / "main.py").write_text(
        f'ACCESS_TOKEN = "{token}"\n'
        "if __name__ == '__main__':\n    run()\n",
        encoding="utf-8",
    )

    report = analyze_repository(tmp_path)
    serialized = json.dumps(report)
    context = render_context(report)

    assert token not in serialized
    assert token not in context


def _large_repository(root: Path) -> None:
    for index in range(150):
        directory = root / "src" / "routes" / f"feature-number-{index:03}"
        directory.mkdir(parents=True)
        (directory / "controller.ts").write_text("export {}\n", encoding="utf-8")
        (directory / "settings.yaml").write_text("a: 1\n", encoding="utf-8")
    (root / "main.py").write_text(
        "if __name__ == '__main__':\n    run()\n", encoding="utf-8"
    )


@pytest.mark.parametrize("limit", [2_000, 4_000, 12_000])
def test_context_keeps_entry_points_and_start_here_when_shortened(
    tmp_path: Path, limit: int
):
    _large_repository(tmp_path)

    context = render_context(analyze_repository(tmp_path), limit)

    assert len(context) <= limit
    entries = context.split("## Entry points")[1].split("##")[0]
    start = context.split("## Start here")[1].split("##")[0]
    assert "`main.py`" in entries
    assert "`main.py`" in start
    assert "more in the full report" in context


def test_report_states_import_coverage_and_excluded_files(tmp_path: Path):
    (tmp_path / "a.ts").write_text("", encoding="utf-8")
    (tmp_path / "main.ts").write_text("import './a'\nimport './gone'\n", encoding="utf-8")
    (tmp_path / "generateSecret.ts").write_text("do-not-copy", encoding="utf-8")

    report = analyze_repository(tmp_path)
    markdown = render_markdown_report(report)

    assert report["schema_version"] == "1.1"
    assert report["import_analysis"]["coverage"] == 0.5
    assert report["excluded_paths"]["secret_like"] == ["generateSecret.ts"]
    assert "1 of 2 local imports (50%)" in markdown
    assert "generateSecret.ts" in markdown
    assert "do-not-copy" not in json.dumps(report) + markdown


def test_version_1_0_report_keys_are_kept(tmp_path: Path):
    report = analyze_repository(tmp_path)

    assert {
        "schema_version", "project", "summary", "files", "directories",
        "manifest_files", "configuration_files", "languages", "dependencies",
        "entry_points", "architecture", "important_files", "importance_scoring",
        "project_structure",
    } <= set(report)


def test_summary_ignores_frameworks_used_only_in_examples(tmp_path: Path):
    for name, framework in (("web", "react"), ("examples/demo", "vue")):
        directory = tmp_path / name
        directory.mkdir(parents=True)
        (directory / "package.json").write_text(
            json.dumps({"dependencies": {framework: "1"}}), encoding="utf-8"
        )

    report = analyze_repository(tmp_path)

    assert "React application" in report["project"]["summary"]
    assert "Vue" not in report["project"]["summary"]
    assert {f["name"] for f in report["dependencies"]["frameworks"]} == {"React", "Vue"}
