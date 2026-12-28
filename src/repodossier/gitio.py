"""Run Git without letting the repository being read run anything."""

import os
import shutil
import subprocess
from pathlib import Path


# A repository's own settings can name programs for Git to run. These options
# override every setting that could do so for the commands RepoDossier uses.
_SAFE_OPTIONS = (
    "--no-pager",
    "--no-optional-locks",
    "--no-replace-objects",
    "-c", "core.fsmonitor=false",
    "-c", f"core.hooksPath={os.devnull}",
    "-c", "core.sshCommand=",
    "-c", "diff.external=",
    "-c", "gpg.program=",
    "-c", "log.showSignature=false",
    "-c", "protocol.allow=never",
)
_TIMEOUT_SECONDS = 180


class GitUnavailable(Exception):
    """Git could not answer; the message is safe to show."""


def find_git(root: Path) -> str:
    found = shutil.which("git")
    if not found:
        raise GitUnavailable("Git is not installed.")
    path = Path(found).resolve()
    # Windows can search the current folder first, so refuse a planted git.exe.
    if path.is_relative_to(Path(root).resolve()):
        raise GitUnavailable("The only Git program found is inside the repository.")
    return str(path)


class GitRepository:
    """Read-only access to one repository's history and changes."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        if not (self.root / ".git").exists():
            raise GitUnavailable("The folder is not the top folder of a Git repository.")
        self._git = find_git(self.root)
        self._filter_options: list[str] | None = None

    def run(self, *arguments: str) -> str:
        return self._execute(arguments).decode("utf-8", errors="replace")

    def commit(self, reference: str) -> str:
        """Return the full ID of the commit that a name points to."""
        try:
            return self.run(
                "rev-parse", "--verify", "--quiet", "--end-of-options", f"{reference}^{{commit}}"
            ).strip()
        except GitUnavailable as error:
            raise GitUnavailable(f"Git does not know the commit or branch '{reference}'.") from error

    def merge_base(self, reference: str) -> str:
        """Return the commit where the current work left another branch."""
        commit = self.commit(reference)
        try:
            return self.run("merge-base", commit, "HEAD").strip()
        except GitUnavailable as error:
            hint = " This copy has only part of its history; fetch all of it." if self.is_shallow() else ""
            raise GitUnavailable(
                f"Git found no shared history between '{reference}' and the current work.{hint}"
            ) from error

    def is_shallow(self) -> bool:
        return self.run("rev-parse", "--is-shallow-repository").strip() == "true"

    def changed_files(self, commit: str) -> list[tuple[str, str, str | None]]:
        """Return (status, path, old path) for differences from a commit to the files on disk."""
        output = self._execute(
            (
                "diff", "--name-status", "-z", "--find-renames", "--no-ext-diff",
                "--no-textconv", "--ignore-submodules=all", commit, "--",
            ),
            self._without_filters(),
        ).decode("utf-8", errors="replace")
        fields = iter(output.split("\0"))
        changes: list[tuple[str, str, str | None]] = []
        for status in fields:
            if not status:
                continue
            path = next(fields)
            if status[0] in "RC":
                changes.append((status[0], next(fields), path))
            else:
                changes.append((status[0], path, None))
        untracked = self.run("ls-files", "--others", "--exclude-standard", "-z")
        changes += [("A", path, None) for path in untracked.split("\0") if path]
        return changes

    def file_at(self, commit: str, path: str) -> bytes | None:
        try:
            return self._execute(("cat-file", "blob", f"{commit}:{path}"))
        except GitUnavailable:
            return None

    def _without_filters(self) -> list[str]:
        """Return options that switch off the content filters a repository defines.

        Comparing files on disk would otherwise run them.
        """
        if self._filter_options is None:
            options = []
            for name in self.run("config", "--list", "--name-only", "-z").split("\0"):
                if not name.lower().startswith("filter."):
                    continue
                if "=" in name or "\n" in name:
                    raise GitUnavailable("The repository's Git settings contain an unsafe filter name.")
                value = "false" if name.lower().endswith(".required") else ""
                options += ["-c", f"{name}={value}"]
            self._filter_options = options
        return self._filter_options

    def _execute(self, arguments: tuple[str, ...], options: list[str] | None = None) -> bytes:
        environment = {
            key: value for key, value in os.environ.items() if not key.startswith("GIT_")
        }
        environment.update(
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_NO_LAZY_FETCH="1",
            GIT_TERMINAL_PROMPT="0",
        )
        command = [self._git, *_SAFE_OPTIONS, *(options or []), "-C", str(self.root), *arguments]
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                check=False,
                env=environment,
                stdin=subprocess.DEVNULL,
                timeout=_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired as error:
            raise GitUnavailable("Git took too long to answer.") from error
        except OSError as error:
            raise GitUnavailable("Git could not be started.") from error
        if result.returncode:
            if b"dubious ownership" in result.stderr:
                raise GitUnavailable("Another user owns this folder, so Git refused to read it.")
            raise GitUnavailable("Git could not read this repository.")
        return result.stdout
