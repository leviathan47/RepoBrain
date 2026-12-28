import json
from pathlib import Path

from repodossier.analyzers.importance import score_important_files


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


def _reference_counts(root: Path, sources: dict[str, str]) -> dict[str, int]:
    for name, content in sources.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    results = score_important_files(root, [Path(name) for name in sources])
    return {item["path"]: item["referenced_by_count"] for item in results}


def test_src_layout_imports_are_counted(tmp_path: Path):
    counts = _reference_counts(
        tmp_path,
        {
            "src/pkg/__init__.py": "",
            "src/pkg/core.py": "",
            "src/pkg/cli.py": "from pkg.core import work\n",
            "tests/test_core.py": "import pkg.core\n",
        },
    )

    assert counts["src/pkg/core.py"] == 2


def test_relative_imports_are_counted(tmp_path: Path):
    counts = _reference_counts(
        tmp_path,
        {
            "src/pkg/__init__.py": "from .core import work\n",
            "src/pkg/core.py": "",
            "src/pkg/sub/__init__.py": "",
            "src/pkg/sub/task.py": "from ..core import work\nfrom ..... import x\n",
        },
    )

    assert counts["src/pkg/core.py"] == 2


def test_same_module_name_in_two_src_projects_is_not_mixed_up(tmp_path: Path):
    counts = _reference_counts(
        tmp_path,
        {
            "apps/a/src/util.py": "",
            "apps/a/src/run.py": "import util\n",
            "apps/b/src/util.py": "",
            "apps/b/tests/test_util.py": "import util\n",
            "apps/b/tests/test_more.py": "import util\n",
            "scripts/other.py": "import util\n",
        },
    )

    assert counts["apps/a/src/util.py"] == 1
    assert counts["apps/b/src/util.py"] == 2


def test_package_exports_do_not_outrank_widely_used_code(tmp_path: Path):
    sources = {"package.json": '{"workspaces":["packages/*"]}', "lib/used.ts": ""}
    for index in range(5):
        sources[f"packages/p{index}/package.json"] = json.dumps(
            {"name": f"p{index}", "main": "index.ts"}
        )
        sources[f"packages/p{index}/index.ts"] = "import '../../lib/used'\n"
    counts = _reference_counts(tmp_path, sources)

    assert next(path for path in counts if path.endswith(".ts")) == "lib/used.ts"


def test_equal_scores_are_ordered_by_references(tmp_path: Path):
    sources = {"a.ts": "", "z.ts": ""}
    for index in range(8):
        sources[f"use{index}.ts"] = "import './z'\n" + (
            "import './a'\n" if index < 5 else ""
        )
    counts = _reference_counts(tmp_path, sources)

    assert list(counts)[:2] == ["z.ts", "a.ts"]
    assert (counts["z.ts"], counts["a.ts"]) == (8, 5)


def test_entry_points_in_fixtures_get_no_ranking_bonus(tmp_path: Path):
    guard = "if __name__ == '__main__':\n    run()\n"
    for name in ("app/main.py", "tests/fixtures/main.py"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(guard, encoding="utf-8")

    results = score_important_files(
        tmp_path, [Path("app/main.py"), Path("tests/fixtures/main.py")]
    )

    assert {item["path"]: item["score"] for item in results} == {
        "app/main.py": 50,
        "tests/fixtures/main.py": 10,
    }
