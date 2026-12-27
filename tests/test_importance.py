from pathlib import Path

from repobrain.analyzers.importance import score_important_files


def test_import_centrality_and_entry_points_are_explained(tmp_path: Path):
    source = tmp_path / "src"
    source.mkdir()
    (source / "core.py").write_text("def work():\n    pass\n", encoding="utf-8")
    (source / "main.py").write_text(
        "from src.core import work\n"
        "if __name__ == '__main__':\n    work()\n",
        encoding="utf-8",
    )

    results = score_important_files(
        tmp_path,
        [Path("src/core.py"), Path("src/main.py"), Path("pyproject.toml")],
        manifest_files=[Path("pyproject.toml")],
    )

    by_path = {item["path"]: item for item in results}
    assert "Likely application entry point" in by_path["src/main.py"]["reasons"]
    assert by_path["src/core.py"]["referenced_by_count"] == 1
    assert any("Referenced by 1" in reason for reason in by_path["src/core.py"]["reasons"])
    assert "Dependency manifest" in by_path["pyproject.toml"]["reasons"]


def test_importance_respects_result_limit(tmp_path: Path):
    files = [Path(f"file-{index}.py") for index in range(4)]

    results = score_important_files(tmp_path, files, max_files=2)

    assert len(results) == 2
