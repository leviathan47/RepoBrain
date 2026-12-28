import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from repodossier.cli import main
from repodossier.compare import compare_reports
from repodossier.core.analyzer import analyze_repository
from repodossier.generators.changes import render_comparison, render_impact
from repodossier.gitio import GitRepository, GitUnavailable
from repodossier.impact import analyze_impact
from repodossier.mcp import Server


def _git(root: Path, *arguments: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.email=a@example.com", "-c", "user.name=A",
         "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *arguments],
        check=True, capture_output=True,
    )


def _write(root: Path, files: dict[str, str]) -> None:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")


def _commit(root: Path, files: dict[str, str] | None = None) -> None:
    _write(root, files or {})
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--allow-empty", "-m", "change")


@pytest.fixture
def shop(tmp_path: Path) -> Path:
    root = tmp_path / "shop"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _commit(root, {
        "pyproject.toml": '[project]\nname = "shop"\ndependencies = ["httpx==1.0"]\n',
        "src/shop/__init__.py": "",
        "src/shop/tax.py": "RATE = 1\n",
        "src/shop/price.py": "from shop.tax import RATE\n",
        "src/shop/main.py": "from shop.price import RATE\n\nif __name__ == '__main__':\n    print(RATE)\n",
        "src/shop/lonely.py": "x = 1\n",
        "tests/test_price.py": "from shop.price import RATE\n",
        "tests/test_lonely.py": "",
    })
    return root


def test_shows_the_chain_that_explains_each_affected_file(shop: Path):
    _write(shop, {"src/shop/tax.py": "RATE = 2\n"})

    report = analyze_impact(shop)
    files = {item["path"]: item for item in report["affected_files"]}

    assert [item["path"] for item in report["changed_files"]] == ["src/shop/tax.py"]
    assert files["src/shop/price.py"]["status"] == "verified"
    assert files["src/shop/main.py"]["status"] == "inferred"
    assert files["src/shop/main.py"]["because"] == [
        {"path": "src/shop/main.py", "line": 1, "imports": "src/shop/price.py"},
        {"path": "src/shop/price.py", "line": 1, "imports": "src/shop/tax.py"},
    ]
    assert report["affected_entry_points"] == ["src/shop/main.py"]
    assert report["tests"] == [{
        "path": "tests/test_price.py", "status": "inferred", "reason": "Reaches src/shop/tax.py in 2 steps",
    }]


def test_depth_limit_stops_the_walk(shop: Path):
    _write(shop, {"src/shop/tax.py": "RATE = 2\n"})

    assert [i["path"] for i in analyze_impact(shop, max_depth=1)["affected_files"]] == ["src/shop/price.py"]


def test_tests_are_matched_by_name_and_gaps_are_not_called_untested(shop: Path):
    _write(shop, {"src/shop/lonely.py": "x = 2\n", "src/shop/new.py": "y = 1\n"})

    report = analyze_impact(shop)
    text = render_impact(report)

    assert report["tests"][0]["reason"] == "Name matches src/shop/lonely.py"
    assert report["changed_without_linked_test"] == ["src/shop/new.py"]
    assert "No linked test was found for" in text and "Another test may still cover" in text


def test_deleted_and_renamed_files_show_broken_imports(shop: Path):
    _commit(shop, {"src/shop/other.py": "from shop.tax import RATE\nfrom shop.tax import RATE as again\n"})
    (shop / "src/shop/tax.py").rename(shop / "src/shop/duty.py")
    (shop / "src/shop/price.py").unlink()
    _git(shop, "add", "-A")

    broken = analyze_impact(shop)["broken_imports"]

    assert {(i["path"], i["imports"], i["moved_to"]) for i in broken} == {
        ("src/shop/other.py", "src/shop/tax.py", "src/shop/duty.py"),
        ("src/shop/main.py", "src/shop/price.py", None),
        ("tests/test_price.py", "src/shop/price.py", None),
    }


def test_every_broken_line_is_listed(shop: Path):
    _commit(shop, {"src/shop/other.py": "from shop.tax import RATE\n\nfrom shop.tax import RATE as again\n"})
    (shop / "src/shop/tax.py").unlink()

    broken = analyze_impact(shop)["broken_imports"]

    assert [item["line"] for item in broken if item["path"] == "src/shop/other.py"] == [1, 3]


def test_compares_a_branch_from_where_it_started(shop: Path):
    _git(shop, "checkout", "-q", "-b", "work")
    _commit(shop, {"src/shop/lonely.py": "x = 2\n"})
    _git(shop, "checkout", "-q", "main")
    _commit(shop, {"src/shop/tax.py": "RATE = 3\n"})
    _git(shop, "checkout", "-q", "work")

    report = analyze_impact(shop, "main")

    assert [item["path"] for item in report["changed_files"]] == ["src/shop/lonely.py"]


def test_dependency_changes(shop: Path):
    _write(shop, {"pyproject.toml": '[project]\nname = "shop"\ndependencies = ["httpx==2.0", "rich"]\n'})

    changes = {i["package"]: (i["change"], i["before"], i["after"]) for i in analyze_impact(shop)["dependency_changes"]}

    assert changes["httpx"] == ("version changed", "==1.0", "==2.0")
    assert changes["rich"][0] == "added"


def test_files_that_usually_change_together(shop: Path):
    for number in range(3):
        _commit(shop, {"src/shop/lonely.py": f"x = {number + 5}\n", "docs/lonely.txt": str(number)})
    _write(shop, {"src/shop/lonely.py": "x = 99\n"})

    item = analyze_impact(shop)["often_changed_together"][0]

    assert (item["path"], item["shared_commits"], item["status"]) == ("docs/lonely.txt", 3, "inferred")


def test_unclear_history_is_explained(shop: Path, tmp_path: Path):
    _commit(shop, {"src/shop/lonely.py": "x = 2\n"})
    _git(tmp_path, "clone", "-q", "--depth", "1", shop.as_uri(), "copy")
    _write(tmp_path / "copy", {"src/shop/lonely.py": "x = 3\n"})

    assert "part of its history" in analyze_impact(tmp_path / "copy")["unknowns"][0]
    with pytest.raises(GitUnavailable, match="does not know"):
        analyze_impact(shop, "missing")
    with pytest.raises(GitUnavailable, match="does not know"):
        analyze_impact(shop, "--output=stolen")
    with pytest.raises(GitUnavailable, match="not the top folder"):
        analyze_impact(tmp_path)


def test_skipped_folders_are_named(shop: Path):
    _commit(shop, {"src/shop/credentials/store.py": "from shop.tax import RATE\n"})
    _write(shop, {"src/shop/tax.py": "RATE = 2\n"})

    assert "src/shop/credentials" in analyze_impact(shop)["unknowns"][0]
    assert "src/shop/credentials" in _call(Server(shop), "file_connections", path="src/shop/tax.py")["content"][0]["text"]


def test_secret_files_are_counted_but_not_named(shop: Path):
    _write(shop, {".env.local": "TOKEN=abc"})

    report = analyze_impact(shop)

    assert ".env.local" not in json.dumps(report)
    assert "1 changed file not read" in report["unknowns"][0]


@pytest.mark.skipif(os.name == "nt", reason="uses a shell script")
def test_hostile_git_settings_do_not_run_programs(shop: Path, tmp_path: Path):
    marker, script = tmp_path / "marker", tmp_path / "run.sh"
    script.write_text(f"#!/bin/sh\necho ran >> '{marker}'\ncat\n", encoding="utf-8")
    script.chmod(0o755)
    _commit(shop, {".gitattributes": "* diff=evil filter=evil\n"})
    for name, value in {
        "core.fsmonitor": script, "core.hooksPath": tmp_path, "core.pager": script, "diff.external": script,
        "diff.evil.command": script, "diff.evil.textconv": script, "filter.evil.clean": script,
        "filter.evil.smudge": script, "filter.evil.process": script, "filter.evil.required": "true",
        "alias.diff": f"!{script}",
    }.items():
        _git(shop, "config", name, str(value))
    _write(shop, {"src/shop/tax.py": "RATE = 2\n"})

    report = analyze_impact(shop)

    assert [item["path"] for item in report["changed_files"]] == ["src/shop/tax.py"]
    assert not marker.exists()


def test_filter_names_that_could_escape_are_refused(shop: Path):
    _git(shop, "config", "filter.a=b.clean", "x")

    with pytest.raises(GitUnavailable, match="unsafe filter"):
        GitRepository(shop).changed_files("HEAD")


def test_cli_prints_tests_only_and_reports_errors(shop: Path, capsysbinary):
    _write(shop, {"src/shop/price.py": "RATE = 9\n"})

    assert main(["impact", str(shop), "--format", "tests"]) == 0
    assert capsysbinary.readouterr().out == b"tests/test_price.py\n"
    assert main(["impact", str(shop), "--base", "missing"]) == 2


def test_compare_reports(shop: Path, tmp_path: Path, capsysbinary):
    old = analyze_repository(shop)
    _write(shop, {
        "src/shop/new.py": "", "pyproject.toml": '[project]\nname = "shop"\ndependencies = ["django==5.0"]\n',
    })
    new = analyze_repository(shop)

    result = compare_reports(old, new)

    assert result["changes"]["New files"] == ["src/shop/new.py"]
    assert result["changes"]["New frameworks"] == ["Django"]
    assert {i["package"]: i["change"] for i in result["dependency_changes"]} == {"django": "added", "httpx": "removed"}
    assert "No difference" in render_comparison(compare_reports(new, new))

    (tmp_path / "old.json").write_text(json.dumps(old), encoding="utf-8")
    (tmp_path / "bad.json").write_text("{}", encoding="utf-8")
    assert main(["compare", str(tmp_path / "old.json"), str(tmp_path / "old.json")]) == 0
    assert main(["compare", str(tmp_path / "old.json"), str(tmp_path / "bad.json")]) == 2


def _call(server: Server, name: str, **arguments) -> dict:
    return server.handle({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments},
    })["result"]


def test_agent_server_answers_questions(shop: Path):
    server = Server(shop)

    assert "src/shop/price.py (line 1)" in _call(server, "file_connections", path="src/shop/tax.py")["content"][0]["text"]
    assert _call(server, "find_files", words="shop tax")["content"][0]["text"] == "src/shop/tax.py (imported by 1)"
    assert "src/shop/main.py" in _call(server, "repository_overview")["content"][0]["text"]
    assert "0 files changed" in _call(server, "change_impact")["content"][0]["text"]
    for path in ("../outside.py", "/etc/passwd", ".git/config"):
        assert _call(server, "file_connections", path=path)["isError"]
    assert _call(server, "file_connections")["isError"]
    assert _call(server, "find_files", words="x", extra="y")["isError"]


def test_agent_server_supports_old_and_new_protocols(shop: Path):
    server = Server(shop)

    def ask(method: str, version: str | None = None, **params) -> dict:
        if version:
            params["_meta"] = {"io.modelcontextprotocol/protocolVersion": version}
        return server.handle({"jsonrpc": "2.0", "id": 7, "method": method, "params": params})

    assert ask("initialize", protocolVersion="2025-06-18")["result"]["protocolVersion"] == "2025-06-18"
    assert ask("initialize", protocolVersion="1999-01-01")["result"]["protocolVersion"] == "2025-11-25"
    assert "resultType" not in ask("tools/list")["result"]
    modern = ask("tools/list", "2026-07-28")["result"]
    assert modern["resultType"] == "complete" and modern["cacheScope"] == "public"
    assert ask("server/discover", "2026-07-28")["result"]["supportedVersions"] == ["2026-07-28"]
    assert ask("tools/list", "1900-01-01")["error"]["code"] == -32022
    assert ask("resources/list")["error"]["code"] == -32601
    assert ask("tools/call", name="delete_everything")["error"]["code"] == -32602
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert server.handle([])["error"]["code"] == -32600


def test_agent_server_keeps_standard_output_clean(shop: Path):
    messages = b'not json\n\n{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"repository_overview"}}\n'
    source = Path(__file__).parents[1] / "src"

    result = subprocess.run(
        [sys.executable, "-m", "repodossier", "mcp", str(shop)], input=messages, capture_output=True, check=True,
        env={**os.environ, "PYTHONPATH": str(source)},
    )

    assert [json.loads(line).get("id") for line in result.stdout.splitlines()] == [None, 2]
