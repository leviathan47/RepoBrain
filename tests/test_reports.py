import json
from pathlib import Path

from repobrain.core.analyzer import analyze_repository
from repobrain.core.config import AnalysisConfig
from repobrain.generators.reports import render_context, write_reports


def test_analysis_and_reports_are_structured_and_local(tmp_path: Path):
    (tmp_path / "main.py").write_text(
        "if __name__ == '__main__':\n    print('hello')\n",
        encoding="utf-8",
    )
    (tmp_path / ".env").write_text("TOKEN=must-not-appear", encoding="utf-8")
    output = tmp_path / "output"

    report = analyze_repository(tmp_path, AnalysisConfig(exclude=("output/**",)))
    written = write_reports(report, output)
    json_report = json.loads((output / "repobrain-report.json").read_text(encoding="utf-8"))
    context = (output / "repobrain-context.md").read_text(encoding="utf-8")

    assert report["summary"]["secret_files_excluded"] == 1
    assert json_report["entry_points"][0]["path"] == "main.py"
    assert {path.name for path in written} == {
        "repobrain-report.json",
        "repobrain-report.md",
        "repobrain-context.md",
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

    assert (tmp_path / "out" / "repobrain-report.json").exists()
    assert not (tmp_path / "out" / "repobrain-report.md").exists()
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
