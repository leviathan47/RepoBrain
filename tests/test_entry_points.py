import json
from pathlib import Path

import pytest

from repobrain.analyzers.entry_points import detect_entry_points
from repobrain.core.scanner import scan_repository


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


def _write_package(directory: Path, manifest: str, entry: str = "src/worker.js") -> None:
    source = directory / entry
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("console.log('ready');\n", encoding="utf-8")
    (directory / "package.json").write_text(manifest, encoding="utf-8")


_START_WORKER = '{"scripts":{"start":"node src/worker.js"}}'


def test_detects_entry_points_in_nested_workspace_packages(tmp_path: Path):
    (tmp_path / "package.json").write_text(
        '{"private":true,"workspaces":["apps/*"]}', encoding="utf-8"
    )
    _write_package(tmp_path / "apps" / "web", _START_WORKER)
    _write_package(tmp_path / "apps" / "api", _START_WORKER)

    results = detect_entry_points(tmp_path, scan_repository(tmp_path))

    assert [(item["path"], item["evidence"]) for item in results] == [
        (
            f"apps/{name}/src/worker.js",
            [f"Declared by apps/{name}/package.json start script"],
        )
        for name in ("api", "web")
    ]


def test_detects_nested_package_without_root_manifest(tmp_path: Path):
    _write_package(tmp_path / "apps" / "api", _START_WORKER)

    results = detect_entry_points(tmp_path, scan_repository(tmp_path))

    assert [item["path"] for item in results] == ["apps/api/src/worker.js"]


@pytest.mark.parametrize("manifest", ["{not json", "[]", "null", '{"scripts":[]}'])
def test_malformed_nested_manifest_does_not_hide_other_packages(
    tmp_path: Path, manifest: str
):
    _write_package(tmp_path / "apps" / "bad", manifest)
    _write_package(tmp_path / "apps" / "good", _START_WORKER)

    results = detect_entry_points(tmp_path, scan_repository(tmp_path))

    assert [item["path"] for item in results] == ["apps/good/src/worker.js"]


@pytest.mark.parametrize(
    "command",
    ["npm run build", "node src/missing.js", "node ../other/src/worker.js"],
)
def test_nested_script_must_resolve_to_a_file_in_its_package(
    tmp_path: Path, command: str
):
    _write_package(
        tmp_path / "apps" / "api", json.dumps({"scripts": {"start": command}})
    )
    _write_package(tmp_path / "apps" / "other", "{}")

    assert detect_entry_points(tmp_path, scan_repository(tmp_path)) == []
