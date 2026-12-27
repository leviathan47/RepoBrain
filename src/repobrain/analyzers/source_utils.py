import logging
from pathlib import Path

from repobrain.core.privacy import is_likely_secret_file


logger = logging.getLogger(__name__)
SOURCE_SUFFIXES = {
    ".c",
    ".cc",
    ".cpp",
    ".cs",
    ".go",
    ".h",
    ".java",
    ".js",
    ".jsx",
    ".kt",
    ".mjs",
    ".php",
    ".py",
    ".rb",
    ".rs",
    ".ts",
    ".tsx",
}


def read_source_file(
    root: Path,
    relative_path: Path,
    max_bytes: int = 256_000,
) -> str | None:
    root = Path(root).resolve()
    relative_path = Path(relative_path)
    if (
        relative_path.is_absolute()
        or ".." in relative_path.parts
        or relative_path.suffix.lower() not in SOURCE_SUFFIXES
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
