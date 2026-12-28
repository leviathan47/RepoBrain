from pathlib import Path

from repodossier.analyzers.languages import detect_languages


def test_detect_python():
    files = [
        Path("main.py"),
        Path("utils.py"),
        Path("index.js"),
    ]

    result = detect_languages(files)

    assert result["total_files"] == 3
    assert result["languages"][0]["language"] == "Python"
    assert result["languages"][0]["files"] == 2


def test_detect_special_files():
    files = [
        Path("Dockerfile"),
        Path("Makefile"),
    ]

    result = detect_languages(files)

    assert result["total_files"] == 2


def test_empty_repository():
    result = detect_languages([])

    assert result["total_files"] == 0
    assert result["languages"] == []