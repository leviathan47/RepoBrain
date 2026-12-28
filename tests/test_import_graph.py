import json
from pathlib import Path

import pytest

from repodossier.core.scanner import scan_repository
from repodossier.graph.imports import build_import_graph


def _graph(root: Path, sources: dict[str, str]):
    for name, content in sources.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return build_import_graph(root, scan_repository(root))


def _edges(graph) -> set[tuple[str, str]]:
    return {(edge.source.as_posix(), edge.target.as_posix()) for edge in graph.edges}


@pytest.mark.parametrize(
    "statement",
    [
        "import a from '../a'",
        "import '../a'",
        "import {\n  one,\n  two,\n} from \"../a\"",
        "export * from '../a'",
        "const a = await import('../a')",
        "const a = await import(/* chunk */ '../a')",
        "const a = require('../a')",
        "import a from '../a.js'",
        "import a from './../a'",
    ],
)
def test_javascript_import_forms_resolve(tmp_path: Path, statement: str):
    graph = _graph(tmp_path, {"src/a.ts": "", "src/x/main.ts": f"{statement}\n"})

    assert _edges(graph) == {("src/x/main.ts", "src/a.ts")}
    assert graph.unresolved == []


@pytest.mark.parametrize(
    "text",
    [
        "// import a from './a'",
        "/* import a from './a' */",
        "const example = \"import a from './a'\"",
        "const template = `\nimport a from './a'\n`",
    ],
)
def test_import_text_in_comments_and_strings_is_not_an_import(
    tmp_path: Path, text: str
):
    graph = _graph(tmp_path, {"a.ts": "", "main.ts": f"{text}\n"})

    assert graph.edges == []


def test_edges_record_the_line_of_the_import(tmp_path: Path):
    graph = _graph(
        tmp_path,
        {
            "a.ts": "",
            "main.ts": "// http://example.com\n\nimport a from './a'\n",
            "b.py": "",
            "run.py": "import os\nimport b\n",
        },
    )

    assert {(e.source.as_posix(), e.line) for e in graph.edges} == {
        ("main.ts", 3),
        ("run.py", 2),
    }


def test_import_cannot_resolve_outside_the_repository(tmp_path: Path):
    root = tmp_path / "repo"
    (tmp_path / "outside.ts").write_text("", encoding="utf-8")
    graph = _graph(root, {"main.ts": "import a from '../outside'\n"})

    assert graph.edges == []
    assert [item.specifier for item in graph.unresolved] == ["../outside"]


@pytest.mark.parametrize("definition", ["npm", "pnpm"])
def test_workspace_packages_resolve(tmp_path: Path, definition: str):
    root_files = (
        {"package.json": '{"workspaces":["packages/*","apps/*"]}'}
        if definition == "npm"
        else {"pnpm-workspace.yaml": "packages:\n  - 'packages/*'\n  - apps/* # apps\n"}
    )
    graph = _graph(
        tmp_path,
        {
            **root_files,
            "packages/ui/package.json": json.dumps(
                {
                    "name": "@x/ui",
                    "main": "index.ts",
                    "exports": {
                        ".": "./index.ts",
                        "./button": {"import": "./src/button.tsx"},
                        "./icons/*": "./src/icons/*.tsx",
                    },
                }
            ),
            "packages/ui/index.ts": "",
            "packages/ui/src/button.tsx": "",
            "packages/ui/src/icons/star.tsx": "",
            "packages/lib/package.json": '{"name":"@x/lib","main":"dist/index.js"}',
            "packages/lib/src/index.ts": "",
            "packages/lib/date.ts": "",
            "apps/web/main.ts": (
                "import '@x/ui'\nimport '@x/ui/button'\nimport '@x/ui/icons/star'\n"
                "import '@x/lib'\nimport '@x/lib/date'\nimport 'react'\n"
            ),
        },
    )

    assert {target for _, target in _edges(graph)} == {
        "packages/ui/index.ts",
        "packages/ui/src/button.tsx",
        "packages/ui/src/icons/star.tsx",
        "packages/lib/src/index.ts",
        "packages/lib/date.ts",
    }
    assert graph.unresolved == []


def test_package_outside_the_workspace_is_not_linked_by_name(tmp_path: Path):
    graph = _graph(
        tmp_path,
        {
            "package.json": '{"workspaces":["apps/*","!apps/old"]}',
            "fixtures/react/package.json": '{"name":"react","main":"index.js"}',
            "fixtures/react/index.js": "",
            "apps/old/package.json": '{"name":"old","main":"index.js"}',
            "apps/old/index.js": "",
            "apps/web/main.ts": "import 'react'\nimport 'old'\n",
        },
    )

    assert graph.edges == []


def test_tsconfig_aliases_resolve_through_extends_and_comments(tmp_path: Path):
    graph = _graph(
        tmp_path,
        {
            "tsconfig.base.json": (
                '{\n  // shared\n  "compilerOptions": {"paths": '
                '{"@/*": ["./web/src/*"], "~conf": ["./web/conf.ts"],},},\n}\n'
            ),
            "web/tsconfig.json": '{"extends": "../tsconfig.base.json"}',
            "web/src/a.ts": "",
            "web/conf.ts": "",
            "web/src/x/main.ts": "import '@/a'\nimport '~conf'\nimport '@/missing'\n",
        },
    )

    assert _edges(graph) == {
        ("web/src/x/main.ts", "web/src/a.ts"),
        ("web/src/x/main.ts", "web/conf.ts"),
    }
    assert [item.specifier for item in graph.unresolved] == ["@/missing"]


def test_tsconfig_project_references_and_base_url(tmp_path: Path):
    graph = _graph(
        tmp_path,
        {
            "a/tsconfig.json": '{"files":[],"references":[{"path":"./tsconfig.app.json"}]}',
            "a/tsconfig.app.json": '{"compilerOptions":{"paths":{"@/*":["./src/*"]}}}',
            "a/src/x.ts": "",
            "a/src/main.ts": "import '@/x'\n",
            "b/tsconfig.json": '{"compilerOptions":{"baseUrl":"src"}}',
            "b/src/util/y.ts": "",
            "b/src/main.ts": "import 'util/y'\n",
        },
    )

    assert _edges(graph) == {
        ("a/src/main.ts", "a/src/x.ts"),
        ("b/src/main.ts", "b/src/util/y.ts"),
    }


def test_circular_tsconfig_extends_does_not_hang(tmp_path: Path):
    graph = _graph(
        tmp_path,
        {
            "tsconfig.json": '{"extends":"./other.json"}',
            "other.json": '{"extends":"./tsconfig.json"}',
            "main.ts": "import '@/x'\n",
        },
    )

    assert len(graph.unresolved) == 1


def test_python_imports_every_name_and_submodule(tmp_path: Path):
    graph = _graph(
        tmp_path,
        {
            "a.py": "",
            "b.py": "",
            "pkg/__init__.py": "",
            "pkg/core.py": "",
            "main.py": "import a, b\nfrom pkg import core\n",
            "note.py": '"""\nimport a\n"""\n# import b\n',
        },
    )

    assert _edges(graph) == {
        ("main.py", "a.py"),
        ("main.py", "b.py"),
        ("main.py", "pkg/core.py"),
    }


def test_python_imports_resolve_from_a_nested_project_root(tmp_path: Path):
    graph = _graph(
        tmp_path,
        {
            "backend/pyproject.toml": "",
            "backend/app/__init__.py": "",
            "backend/app/core.py": "",
            "backend/app/main.py": "from app.core import x\nfrom .gone import y\n"
            "from app.lost.deep import z\n",
        },
    )

    assert _edges(graph) == {("backend/app/main.py", "backend/app/core.py")}
    assert [item.specifier for item in graph.unresolved] == [
        ".gone.y",
        "app.lost.deep.z",
    ]


def test_python_with_syntax_errors_is_still_read(tmp_path: Path):
    graph = _graph(tmp_path, {"a.py": "", "old.py": "import a\nprint 'python 2'\n"})

    assert _edges(graph) == {("old.py", "a.py")}


def test_summary_reports_coverage(tmp_path: Path):
    graph = _graph(
        tmp_path, {"a.ts": "", "main.ts": "import './a'\nimport './gone'\n"}
    )

    summary = graph.summary()

    assert summary["local_imports"] == 2
    assert summary["resolved"] == 1
    assert summary["unresolved"] == 1
    assert summary["coverage"] == 0.5
    assert summary["unresolved_examples"] == [
        {"path": "main.ts", "line": 2, "import": "./gone"}
    ]
