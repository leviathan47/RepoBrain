import json
from pathlib import Path

import pytest

from repodossier.analyzers.entry_points import detect_entry_points
from repodossier.analyzers.entry_points import detect_package_exports
from repodossier.core.scanner import scan_repository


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


def _scan_entries(root: Path, sources: dict[str, str]) -> dict[str, dict]:
    for name, content in sources.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return {
        item["path"]: item
        for item in detect_entry_points(root, scan_repository(root))
    }


def test_nested_package_main_is_an_export_not_an_entry_point(tmp_path: Path):
    _write_package(tmp_path / "packages" / "ui", '{"main":"index.js"}', "index.js")
    files = scan_repository(tmp_path)

    assert detect_entry_points(tmp_path, files) == []
    assert detect_package_exports(tmp_path, files) == [
        {"path": "packages/ui/index.js", "manifest": "packages/ui/package.json"}
    ]


def test_package_bin_is_traced_to_its_source(tmp_path: Path):
    entries = _scan_entries(
        tmp_path,
        {
            "packages/a/package.json": '{"bin":{"a":"dist/cli.js"}}',
            "packages/a/src/cli.ts": "",
            "packages/b/package.json": '{"bin":"./run.js"}',
            "packages/b/run.js": "",
        },
    )

    assert entries["packages/a/src/cli.ts"]["evidence"] == [
        "Declared by packages/a/package.json bin (likely source of dist/cli.js)"
    ]
    assert entries["packages/b/run.js"]["evidence"] == [
        "Declared by packages/b/package.json bin"
    ]


@pytest.mark.parametrize(
    "manifest",
    [
        '[project.scripts]\ntool = "pkg.run:main"\n',
        '[tool.poetry.scripts]\ntool = "pkg.run:main"\n',
    ],
)
@pytest.mark.parametrize("source", ["pkg/run.py", "src/pkg/run.py"])
def test_pyproject_scripts_are_entry_points(
    tmp_path: Path, manifest: str, source: str
):
    entries = _scan_entries(
        tmp_path, {"app/pyproject.toml": manifest, f"app/{source}": ""}
    )

    assert entries[f"app/{source}"]["evidence"] == [
        "Declared by app/pyproject.toml script tool"
    ]


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("cmd/server/main.go", "package main\n\nfunc main() {\n}\n"),
        ("src/Shop.java", "class Shop { public static void main(String[] a) {} }"),
        ("server.mjs", "app.listen(3000)"),
        ("web/src/main.tsx", "createRoot(node).render(app)"),
        ("tool/src/bin/extra.rs", "fn main() {}"),
        ("public/index.php", "<?php $app->run();"),
    ],
)
def test_detects_entry_points_across_languages(tmp_path: Path, name, content):
    assert list(_scan_entries(tmp_path, {name: content})) == [name]


def test_go_library_function_named_main_is_not_an_entry_point(tmp_path: Path):
    assert _scan_entries(tmp_path, {"lib.go": "package lib\nfunc main() {}\n"}) == {}


def test_start_script_with_flags_is_resolved(tmp_path: Path):
    entries = _scan_entries(
        tmp_path,
        {
            "package.json": '{"scripts":{"start":"nodemon --inspect src/run.js"}}',
            "src/run.js": "",
        },
    )

    assert list(entries) == ["src/run.js"]


def test_entry_points_in_tests_and_examples_are_marked_and_listed_last(tmp_path: Path):
    guard = "if __name__ == '__main__':\n    run()\n"
    entries = _scan_entries(
        tmp_path, {"examples/demo/main.py": guard, "zeta/main.py": guard}
    )

    assert [(p, e["auxiliary"]) for p, e in entries.items()] == [
        ("zeta/main.py", False),
        ("examples/demo/main.py", True),
    ]


def test_framework_definitions_are_not_application_startup(tmp_path: Path):
    entries = _scan_entries(
        tmp_path,
        {
            "lib/app.py": "class Flask(Scaffold):\n    pass\n",
            "lib/wsgi.py": "def get_wsgi_application():\n    pass\n",
        },
    )

    assert entries == {}


def test_python_module_launcher_is_an_entry_point(tmp_path: Path):
    entries = _scan_entries(
        tmp_path, {"pkg/__main__.py": "from .cli import main\n\nmain()\n"}
    )

    assert list(entries) == ["pkg/__main__.py"]
