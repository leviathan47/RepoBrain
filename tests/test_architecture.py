from pathlib import Path

from repodossier.analyzers.architecture import analyze_architecture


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


def test_test_directories_need_a_whole_word(tmp_path: Path):
    directories = ["latest", "respect", "inspector", "tests", "api-tests", "MyApp.Tests", "e2e"]

    result = analyze_architecture(tmp_path, [], [Path(name) for name in directories])

    assert result["test_directories"] == ["MyApp.Tests", "api-tests", "e2e", "tests"]


def test_database_indicators_ignore_documents_and_partial_words(tmp_path: Path):
    files = [
        "docs/schema-notes.md",
        "src/databaseless.py",
        "app/migrations/0001_initial.py",
        "prisma/schema.prisma",
        "src/db/client.ts",
    ]

    result = analyze_architecture(tmp_path, [Path(name) for name in files])

    assert result["database_indicators"] == [
        "app/migrations/0001_initial.py",
        "prisma/schema.prisma",
        "src/db/client.ts",
    ]
