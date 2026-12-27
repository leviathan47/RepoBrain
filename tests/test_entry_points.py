from pathlib import Path

from repobrain.analyzers.entry_points import detect_entry_points


def test_detects_contextual_python_entry_point(tmp_path: Path):
    entry = tmp_path / "main.py"
    entry.write_text(
        "from fastapi import FastAPI\napp = FastAPI()\n"
        "if __name__ == '__main__':\n    run()\n",
        encoding="utf-8",
    )
    (tmp_path / "app.py").write_text("def helper():\n    return 1\n", encoding="utf-8")

    results = detect_entry_points(tmp_path, [Path("main.py"), Path("app.py")])

    assert [item["path"] for item in results] == ["main.py"]
    assert "Python main guard" in results[0]["evidence"]
    assert results[0]["confidence"] >= 0.55


def test_detects_package_declared_javascript_entry_point(tmp_path: Path):
    (tmp_path / "package.json").write_text(
        '{"main":"bootstrap.js","scripts":{"start":"node bootstrap.js"}}',
        encoding="utf-8",
    )
    (tmp_path / "bootstrap.js").write_text("startApplication();", encoding="utf-8")

    results = detect_entry_points(
        tmp_path,
        [Path("bootstrap.js"), Path("package.json")],
    )

    assert results[0]["path"] == "bootstrap.js"
    assert "Declared by package.json main" in results[0]["evidence"]


def test_does_not_report_secret_source_as_entry_point(tmp_path: Path):
    secret_source = tmp_path / "secrets.py"
    secret_source.write_text(
        "if __name__ == '__main__':\n    print('never analyze')\n",
        encoding="utf-8",
    )

    assert detect_entry_points(tmp_path, [Path("secrets.py")]) == []


def test_ignored_package_manifest_cannot_define_an_entry_point(tmp_path: Path):
    (tmp_path / ".gitignore").write_text("package.json\n", encoding="utf-8")
    (tmp_path / "package.json").write_text(
        '{"main":"bootstrap.js"}',
        encoding="utf-8",
    )
    (tmp_path / "bootstrap.js").write_text("startApplication();", encoding="utf-8")

    assert detect_entry_points(tmp_path, [Path("bootstrap.js")]) == []
