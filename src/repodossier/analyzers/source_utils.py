import logging
import re
from functools import lru_cache
from pathlib import Path

from repodossier.core.privacy import is_likely_secret_file


logger = logging.getLogger(__name__)
SOURCE_SUFFIXES = {
    ".c",
    ".cc",
    ".cjs",
    ".cpp",
    ".cs",
    ".cts",
    ".go",
    ".h",
    ".java",
    ".js",
    ".jsx",
    ".kt",
    ".mjs",
    ".mts",
    ".php",
    ".py",
    ".rb",
    ".rs",
    ".ts",
    ".tsx",
}


_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
_TEST_WORDS = {"spec", "specs", "test", "testdata", "testing", "tests"}
_EXAMPLE_WORDS = {"example", "examples", "fixture", "fixtures", "sample", "samples"}


@lru_cache(maxsize=4096)
def name_words(name: str) -> frozenset[str]:
    """Split a file or directory name into lower-case words."""
    return frozenset(word.lower() for word in _WORD.findall(name))


def is_test_name(name: str) -> bool:
    return name.lower() == "e2e" or bool(name_words(name) & _TEST_WORDS)


def is_auxiliary_path(path: Path) -> bool:
    """Return whether a file sits in a test, example or fixture directory."""
    return any(
        is_test_name(part) or name_words(part) & _EXAMPLE_WORDS
        for part in path.parts[:-1]
    )


def read_source_file(
    root: Path,
    relative_path: Path,
    max_bytes: int = 256_000,
) -> str | None:
    if Path(relative_path).suffix.lower() not in SOURCE_SUFFIXES:
        return None
    return read_text_file(root, relative_path, max_bytes)


def read_text_file(
    root: Path,
    relative_path: Path,
    max_bytes: int = 1_000_000,
) -> str | None:
    """Read a repository file, refusing secrets, symlinks and outside paths."""
    root = Path(root).resolve()
    relative_path = Path(relative_path)
    if (
        relative_path.is_absolute()
        or ".." in relative_path.parts
        or is_likely_secret_file(relative_path)
    ):
        return None

    candidate = root / relative_path
    try:
        current = candidate
        while current != root:
            if current.is_symlink():
                return None
            current = current.parent
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root)
        size = candidate.stat(follow_symlinks=False).st_size
        if size > max_bytes or not candidate.is_file():
            return None
        with candidate.open("rb") as source:
            data = source.read(max_bytes + 1)
        if len(data) > max_bytes:
            return None
        return data.decode("utf-8", errors="replace")
    except (OSError, ValueError) as error:
        logger.warning(
            "Unable to analyze %s (%s)",
            relative_path.as_posix(),
            type(error).__name__,
        )
        return None
