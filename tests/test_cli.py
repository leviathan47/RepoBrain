import json
import subprocess
import sys
from pathlib import Path

import pytest

from repodossier import __version__
from repodossier.cli import main


def test_cli_analyze_writes_reports(tmp_path: Path, capsys):
    repository = tmp_path / "repository"
    repository.mkdir()
    (repository / "main.py").write_text(
        "if __name__ == '__main__':\n    run()\n",
        encoding="utf-8",
    )
    output = tmp_path / "reports"

    exit_code = main(
        [
            "analyze",
            str(repository),
            "--output",
            str(output),
            "--format",
            "json",
            "--max-context-chars",
            "2000",
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "Analysis complete" in captured.err
    parsed = json.loads((output / "repodossier-report.json").read_text(encoding="utf-8"))
    assert parsed["entry_points"][0]["path"] == "main.py"
    assert (output / "repodossier-context.md").exists()
    assert not (output / "repodossier-report.md").exists()


def test_cli_returns_clear_error_for_invalid_directory(tmp_path: Path, capsys):
    exit_code = main(["analyze", str(tmp_path / "missing")])

    assert exit_code == 2
    assert "Error:" in capsys.readouterr().err


def test_cli_help_and_version(capsys):
    with pytest.raises(SystemExit) as help_exit:
        main(["--help"])
    assert help_exit.value.code == 0
    assert "analyze" in capsys.readouterr().out

    with pytest.raises(SystemExit) as version_exit:
        main(["--version"])
    assert version_exit.value.code == 0
    assert f"repodossier {__version__}" in capsys.readouterr().out


def test_cli_respects_excludes_and_file_size_limits(tmp_path: Path):
    repository = tmp_path / "repository"
    repository.mkdir()
    (repository / "main.py").write_text("pass", encoding="utf-8")
    (repository / "large.py").write_text("x" * 100, encoding="utf-8")
    output = tmp_path / "reports"

    assert (
        main(
            [
                "analyze",
                str(repository),
                "--output",
                str(output),
                "--exclude",
                "main.py",
                "--max-file-size",
                "50",
            ]
        )
        == 0
    )
    report = json.loads((output / "repodossier-report.json").read_text(encoding="utf-8"))
    assert report["files"] == []


def test_cli_excludes_reports_when_output_is_repository_root(tmp_path: Path):
    (tmp_path / "main.py").write_text("pass", encoding="utf-8")

    assert main(["analyze", str(tmp_path), "--output", str(tmp_path)]) == 0
    assert main(["analyze", str(tmp_path), "--output", str(tmp_path)]) == 0

    report = json.loads(
        (tmp_path / "repodossier-report.json").read_text(encoding="utf-8")
    )
    assert "repodossier-report.json" not in report["files"]


def test_module_entry_point_reports_version():
    result = subprocess.run(
        [sys.executable, "-m", "repodossier", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert f"repodossier {__version__}" in result.stdout


def test_cli_uses_default_output_directory(tmp_path: Path):
    (tmp_path / "main.py").write_text("pass", encoding="utf-8")

    assert main(["analyze", str(tmp_path)]) == 0

    assert (tmp_path / "repodossier-output" / "repodossier-report.json").exists()
