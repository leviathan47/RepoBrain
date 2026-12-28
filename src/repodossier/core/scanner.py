import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from pathspec import GitIgnoreSpec

from repodossier.core.privacy import is_likely_secret_file


logger = logging.getLogger(__name__)

IGNORED_DIRECTORIES = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".aws",
    ".gnupg",
    ".secrets",
    ".ssh",
    ".terraform",
    "secrets",
    "repodossier-output",
    "repobrain-output",  # Reports written before the project was renamed.
}

MANIFEST_FILENAMES = {
    "requirements.txt",
    "pyproject.toml",
    "package.json",
    "Cargo.toml",
    "go.mod",
    "Gemfile",
    "composer.json",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "Pipfile",
}
CONFIG_FILENAMES = {
    ".gitignore",
    "Dockerfile",
    "Makefile",
    "Jenkinsfile",
    "tox.ini",
    "pytest.ini",
    "mypy.ini",
}
CONFIG_SUFFIXES = {".ini", ".cfg", ".toml", ".yaml", ".yml"}
DEFAULT_MAX_FILE_SIZE = 1_000_000


@dataclass
class ScanResult:
    files: list[Path] = field(default_factory=list)
    directories: list[Path] = field(default_factory=list)
    manifest_files: list[Path] = field(default_factory=list)
    configuration_files: list[Path] = field(default_factory=list)
    excluded_secret_files: list[Path] = field(default_factory=list)
    excluded_secret_directories: list[Path] = field(default_factory=list)
    skipped_large_files: list[Path] = field(default_factory=list)
    inaccessible_paths: list[Path] = field(default_factory=list)
    skipped_symlinks: list[Path] = field(default_factory=list)


IgnoreScope = tuple[Path, GitIgnoreSpec]


def _read_ignore_file(
    path: Path,
    relative_directory: Path,
    max_file_size: int,
) -> IgnoreScope | None:
    try:
        if path.stat(follow_symlinks=False).st_size > max_file_size:
            logger.warning(
                "Skipping directory %s because its ignore file exceeds the size limit",
                relative_directory.as_posix() or ".",
            )
            return None
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as error:
        logger.warning(
            "Skipping directory %s because its ignore file is unreadable (%s)",
            relative_directory.as_posix() or ".",
            type(error).__name__,
        )
        return None
    return relative_directory, GitIgnoreSpec.from_lines(lines)


def _is_ignored(
    relative_path: Path,
    is_directory: bool,
    scopes: list[IgnoreScope],
    explicit_spec: GitIgnoreSpec | None,
) -> bool:
    ignored = False
    suffix = "/" if is_directory else ""

    for base, spec in scopes:
        try:
            local_path = relative_path.relative_to(base).as_posix() + suffix
        except ValueError:
            continue
        match = spec.check_file(local_path)
        if match.index is not None:
            ignored = match.include

    if explicit_spec is not None:
        match = explicit_spec.check_file(relative_path.as_posix() + suffix)
        if match.index is not None:
            ignored = match.include

    return ignored


def scan_repository_details(
    root: Path,
    max_file_size: int = DEFAULT_MAX_FILE_SIZE,
    exclude: tuple[str, ...] | list[str] = (),
) -> ScanResult:
    root = Path(root).expanduser().resolve()
    if not root.exists():
        raise FileNotFoundError(f"Directory not found: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"Not a directory: {root}")
    if max_file_size <= 0:
        raise ValueError("max_file_size must be greater than zero")

    explicit_spec = GitIgnoreSpec.from_lines(exclude) if exclude else None
    result = ScanResult()

    def walk(relative_directory: Path, inherited_scopes: list[IgnoreScope]) -> None:
        directory = root / relative_directory
        scopes = list(inherited_scopes)
        ignore_file = directory / ".gitignore"
        if ignore_file.is_symlink():
            logger.warning(
                "Skipping directory %s because its ignore file is a symlink",
                relative_directory.as_posix() or ".",
            )
            return
        if ignore_file.is_file():
            scope = _read_ignore_file(
                ignore_file,
                relative_directory,
                max_file_size,
            )
            if scope is not None:
                scopes.append(scope)
            else:
                return

        try:
            with os.scandir(directory) as iterator:
                entries = sorted(iterator, key=lambda entry: entry.name.lower())
        except OSError as error:
            if relative_directory != Path("."):
                result.inaccessible_paths.append(relative_directory)
            logger.warning(
                "Could not scan directory %s (%s)",
                relative_directory,
                type(error).__name__,
            )
            return

        for entry in entries:
            relative_path = relative_directory / entry.name
            try:
                if entry.is_symlink():
                    result.skipped_symlinks.append(relative_path)
                    continue

                is_directory = entry.is_dir(follow_symlinks=False)
                if _is_ignored(relative_path, is_directory, scopes, explicit_spec):
                    continue

                if is_directory:
                    if is_likely_secret_file(relative_path):
                        result.excluded_secret_directories.append(relative_path)
                        continue
                    if entry.name.lower() in IGNORED_DIRECTORIES:
                        continue
                    result.directories.append(relative_path)
                    walk(relative_path, scopes)
                    continue

                if not entry.is_file(follow_symlinks=False):
                    continue
                if is_likely_secret_file(relative_path):
                    result.excluded_secret_files.append(relative_path)
                    continue

                try:
                    size = entry.stat(follow_symlinks=False).st_size
                except OSError as error:
                    result.inaccessible_paths.append(relative_path)
                    logger.warning(
                        "Could not inspect file %s (%s)",
                        relative_path,
                        type(error).__name__,
                    )
                    continue
                if size > max_file_size:
                    result.skipped_large_files.append(relative_path)
                    continue

                result.files.append(relative_path)
                lower_name = entry.name.lower()
                if entry.name in MANIFEST_FILENAMES or lower_name in {
                    name.lower() for name in MANIFEST_FILENAMES
                } or (
                    lower_name.startswith("requirements")
                    and lower_name.endswith(".txt")
                ):
                    result.manifest_files.append(relative_path)
                if (
                    entry.name in CONFIG_FILENAMES
                    or relative_path.suffix.lower() in CONFIG_SUFFIXES
                ):
                    result.configuration_files.append(relative_path)
            except OSError as error:
                result.inaccessible_paths.append(relative_path)
                logger.warning(
                    "Could not inspect path %s (%s)",
                    relative_path,
                    type(error).__name__,
                )

    walk(Path("."), [])
    for paths in (
        result.files,
        result.directories,
        result.manifest_files,
        result.configuration_files,
        result.excluded_secret_files,
        result.excluded_secret_directories,
        result.skipped_large_files,
        result.inaccessible_paths,
        result.skipped_symlinks,
    ):
        paths.sort()
    return result


def scan_repository(
    root: Path,
    max_file_size: int = DEFAULT_MAX_FILE_SIZE,
    exclude: tuple[str, ...] | list[str] = (),
) -> list[Path]:
    return scan_repository_details(root, max_file_size, exclude).files
