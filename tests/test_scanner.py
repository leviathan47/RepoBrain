import os
from pathlib import Path

import pytest

from repodossier.core.scanner import scan_repository
from repodossier.core.scanner import scan_repository_details


def test_scanner_finds_files(tmp_path: Path):
    (tmp_path / "main.py").write_text("print('hello')")

    files = scan_repository(tmp_path)

    assert Path("main.py") in files


def test_scanner_ignores_git(tmp_path: Path):
    git_dir = tmp_path / ".git"
    git_dir.mkdir()

    (git_dir / "config").write_text("test")
    (tmp_path / "main.py").write_text("test")

    files = scan_repository(tmp_path)

    assert Path("main.py") in files
    assert not any(".git" in file.parts for file in files)


def test_scanner_ignores_node_modules(tmp_path: Path):
    node_dir = tmp_path / "node_modules"
    node_dir.mkdir()

    (node_dir / "package.json").write_text("{}")
    (tmp_path / "index.js").write_text("console.log('hello')")

    files = scan_repository(tmp_path)

    assert Path("index.js") in files
    assert not any("node_modules" in file.parts for file in files)


def test_scanner_ignores_large_files(tmp_path: Path):
    (tmp_path / "large.bin").write_bytes(b"x" * 100)

    files = scan_repository(tmp_path, max_file_size=50)

    assert Path("large.bin") not in files


def test_scanner_respects_root_and_nested_gitignore(tmp_path: Path):
    (tmp_path / ".gitignore").write_text("*.log\n!keep.log\n", encoding="utf-8")
    (tmp_path / "ignored.log").write_text("ignored", encoding="utf-8")
    (tmp_path / "keep.log").write_text("included", encoding="utf-8")
    nested = tmp_path / "src"
    nested.mkdir()
    (nested / ".gitignore").write_text("*.tmp\n", encoding="utf-8")
    (nested / "ignored.tmp").write_text("ignored", encoding="utf-8")
    (nested / "kept.py").write_text("pass", encoding="utf-8")

    result = scan_repository_details(tmp_path)

    assert Path("ignored.log") not in result.files
    assert Path("keep.log") in result.files
    assert Path("src/ignored.tmp") not in result.files
    assert Path("src/kept.py") in result.files
    assert Path("src") in result.directories
    assert Path(".gitignore") in result.configuration_files
    assert Path("src/.gitignore") in result.configuration_files


def test_scanner_excludes_secrets_and_identifies_manifests(tmp_path: Path):
    (tmp_path / ".env").write_text("TOKEN=do-not-report", encoding="utf-8")
    config = tmp_path / "config"
    config.mkdir()
    (config / "secrets.yaml").write_text("password: do-not-report", encoding="utf-8")
    secret_directory = tmp_path / ".aws"
    secret_directory.mkdir()
    (secret_directory / "credentials").write_text("do-not-read", encoding="utf-8")
    (tmp_path / "credentials-production.json").write_text(
        "do-not-read",
        encoding="utf-8",
    )
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")

    result = scan_repository_details(tmp_path)

    assert Path(".env") not in result.files
    assert Path("config/secrets.yaml") not in result.files
    assert Path(".aws/credentials") not in result.files
    assert Path("credentials-production.json") not in result.files
    assert set(result.excluded_secret_files) == {
        Path(".env"),
        Path("config/secrets.yaml"),
        Path("credentials-production.json"),
    }
    assert result.manifest_files == [Path("package.json")]


def test_scanner_applies_explicit_excludes(tmp_path: Path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "design.md").write_text("private", encoding="utf-8")
    (tmp_path / "main.py").write_text("pass", encoding="utf-8")

    assert scan_repository(tmp_path, exclude=("docs/**",)) == [Path("main.py")]


def test_scanner_skips_symlinks(tmp_path: Path):
    outside = tmp_path.parent / f"{tmp_path.name}-outside.txt"
    outside.write_text("outside", encoding="utf-8")
    link = tmp_path / "outside.txt"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("Creating symlinks is not permitted in this environment")

    result = scan_repository_details(tmp_path)

    assert link.is_symlink()
    assert Path("outside.txt") not in result.files
    assert result.skipped_symlinks == [Path("outside.txt")]


def test_scanner_rejects_invalid_roots_and_limits(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        scan_repository(tmp_path / "missing")

    file_path = tmp_path / "file.txt"
    file_path.write_text("content", encoding="utf-8")
    with pytest.raises(NotADirectoryError):
        scan_repository(file_path)
    with pytest.raises(ValueError, match="greater than zero"):
        scan_repository(tmp_path, max_file_size=0)


def test_scanner_fails_closed_for_oversized_ignore_file(tmp_path: Path):
    (tmp_path / ".gitignore").write_text("ignore all", encoding="utf-8")
    (tmp_path / "main.py").write_text("pass", encoding="utf-8")

    assert scan_repository(tmp_path, max_file_size=2) == []


def test_scanner_reports_inaccessible_directories(tmp_path: Path, monkeypatch):
    restricted = tmp_path / "restricted"
    restricted.mkdir()
    (restricted / "hidden.py").write_text("pass", encoding="utf-8")
    (tmp_path / "visible.py").write_text("pass", encoding="utf-8")
    original_scandir = os.scandir

    def guarded_scandir(path):
        if Path(path).name == "restricted":
            raise PermissionError("test permission denial")
        return original_scandir(path)

    monkeypatch.setattr("repodossier.core.scanner.os.scandir", guarded_scandir)

    result = scan_repository_details(tmp_path)

    assert Path("visible.py") in result.files
    assert Path("restricted/hidden.py") not in result.files
    assert result.inaccessible_paths == [Path("restricted")]

def test_scanner_identifies_requirement_variants_as_manifests(tmp_path: Path):
    for name in ("requirements-dev.txt", "requirements.txt", "requirements-secrets.txt"):
        (tmp_path / name).write_text("pytest\n", encoding="utf-8")

    result = scan_repository_details(tmp_path)

    assert result.manifest_files == [
        Path("requirements-dev.txt"),
        Path("requirements.txt"),
    ]
