from pathlib import Path

from repobrain.analyzers.architecture import analyze_architecture


def test_architecture_uses_paths_and_source_evidence(tmp_path: Path):
    api = tmp_path / "src" / "api"
    tests = tmp_path / "tests"
    api.mkdir(parents=True)
    tests.mkdir()
    (api / "routes.py").write_text(
        "@app.get('/health')\ndef health():\n    return 'ok'\n",
        encoding="utf-8",
    )
    (tmp_path / "Dockerfile").write_text("FROM python:3.11\n", encoding="utf-8")

    result = analyze_architecture(
        tmp_path,
        [Path("src/api/routes.py"), Path("Dockerfile")],
        [Path("src"), Path("src/api"), Path("tests")],
        [Path("Dockerfile")],
    )

    assert result["source_directories"] == ["src"]
    assert result["layers"]["api"] == ["src/api"]
    assert result["route_files"] == ["src/api/routes.py"]
    assert result["test_directories"] == ["tests"]
    assert result["infrastructure_indicators"] == ["Dockerfile"]


def test_architecture_reports_dependency_database_evidence(tmp_path: Path):
    result = analyze_architecture(
        tmp_path,
        [],
        dependencies={
            "dependencies": [
                {"name": "sqlalchemy"},
            ]
        },
    )

    assert result["database_indicators"] == ["dependency:sqlalchemy"]
