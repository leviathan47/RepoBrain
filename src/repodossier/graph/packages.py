import json
import re
from pathlib import Path

from repodossier.analyzers.source_utils import read_text_file


_BUILD_DIRECTORIES = {"build", "cjs", "dist", "es", "esm", "lib", "out"}
_SOURCE_EXTENSIONS = (".ts", ".tsx", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs")


def load_json(root: Path, relative_path: Path) -> dict:
    """Read a JSON object, allowing the comments that tsconfig files contain."""
    text = read_text_file(root, relative_path)
    if text is None:
        return {}
    text = text.removeprefix("\ufeff")
    try:
        data = json.loads(text)
    except ValueError:
        try:
            data = json.loads(_strip_json_comments(text))
        except (ValueError, RecursionError):
            return {}
    except RecursionError:
        return {}
    return data if isinstance(data, dict) else {}


def _strip_json_comments(text: str) -> str:
    def keep_strings(match: re.Match) -> str:
        return match.group(0) if match.group(0).startswith('"') else ""

    string = r'"(?:\\.|[^"\\])*"'
    text = re.sub(rf"{string}|//[^\n]*|/\*.*?\*/", keep_strings, text, flags=re.DOTALL)
    return re.sub(rf"{string}|,(?=\s*[}}\]])", keep_strings, text)


def built_source_candidates(path: Path) -> list[Path]:
    """Return likely sources of a build output, such as dist/cli.js."""
    for index, part in enumerate(path.parts[:-1]):
        if part in _BUILD_DIRECTORIES:
            name = re.sub(r"(?:\.d)?\.[cm]?[jt]sx?$", "", path.name)
            base = Path(*path.parts[:index])
            rest = path.parts[index + 1 : -1]
            return [
                base.joinpath(*prefix, *rest, f"{name}{extension}")
                for prefix in (("src",), ())
                for extension in _SOURCE_EXTENSIONS
            ]
    return []


class Workspaces:
    """Packages that npm, Yarn, Bun or pnpm link together inside the repository."""

    def __init__(self, root: Path, files: list[Path]) -> None:
        self.manifests = {
            path.parent: load_json(root, path)
            for path in files
            if path.name == "package.json"
        }
        self._named = [
            (name, package.as_posix(), package)
            for package, manifest in self.manifests.items()
            if isinstance(name := manifest.get("name"), str) and name
        ]
        self._packages: dict[Path, dict[str, Path]] = {}
        for directory, manifest in self.manifests.items():
            patterns = manifest.get("workspaces")
            if isinstance(patterns, dict):
                patterns = patterns.get("packages")
            if isinstance(patterns, list):
                self._add_workspace(directory, patterns)
        for path in files:
            if path.name == "pnpm-workspace.yaml":
                text = read_text_file(root, path) or ""
                self._add_workspace(path.parent, _pnpm_packages(text))

    def _add_workspace(self, directory: Path, patterns: list) -> None:
        rules = [
            (not pattern.startswith("!"), _glob(pattern.lstrip("!")))
            for pattern in patterns
            if isinstance(pattern, str)
        ]
        base = directory.as_posix()
        prefix = "" if base == "." else f"{base}/"
        packages: dict[str, Path] = {}
        for name, path, package in self._named:
            if path == base:
                relative = "."
            elif path.startswith(prefix):
                relative = path[len(prefix) :]
            else:
                continue
            included = relative == "."
            for include, pattern in rules:
                if pattern.fullmatch(relative):
                    included = include
            if included:
                packages.setdefault(name, package)
        self._packages.setdefault(directory, {}).update(packages)

    def find(self, specifier: str, importer: Path) -> tuple[Path, str] | None:
        """Return the package directory and the path imported inside it."""
        parts = specifier.split("/")
        size = 2 if specifier.startswith("@") else 1
        name, inner = "/".join(parts[:size]), "/".join(parts[size:])
        for parent in importer.parents:
            manifest = self.manifests.get(parent)
            if manifest is not None:
                if manifest.get("name") == name:
                    return parent, inner
                break
        for parent in importer.parents:
            package = self._packages.get(parent, {}).get(name)
            if package is not None:
                return package, inner
        return None


def _pnpm_packages(text: str) -> list[str]:
    patterns = []
    in_packages = False
    for line in text.splitlines():
        if re.match(r"packages\s*:", line):
            in_packages = True
        elif in_packages and (match := re.match(r"\s*-\s+(.+)$", line)):
            value = match.group(1).strip()
            quoted = re.match(r"(['\"])(.*?)\1", value)
            patterns.append(quoted.group(2) if quoted else value.split(" #")[0].strip())
        elif in_packages and re.match(r"[^\s#]", line):
            break
    return patterns


def _glob(pattern: str) -> re.Pattern:
    pattern = pattern.removeprefix("./").rstrip("/")
    expression = ""
    for token in re.split(r"(\*\*/|/\*\*|\*\*|\*)", pattern):
        expression += {
            "**/": r"(?:[^/]+/)*",
            "/**": r"(?:/[^/]+)*",
            "**": r".*",
            "*": r"[^/]*",
        }.get(token, re.escape(token))
    return re.compile(expression)
