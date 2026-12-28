import posixpath
import re
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path

from repodossier.graph.packages import Workspaces, built_source_candidates, load_json


# Comments and other strings are matched first so text inside them is ignored.
_TOKENS = re.compile(
    r"""//[^\n]*|/\*.*?\*/
    |(?<![\w$.])(?:from|import)\s*(["'])(?P<static>[^"'\n]+)\1
    |(?<![\w$.])(?:import|require)\s*\(\s*(?:/\*.*?\*/\s*)*(["'])(?P<call>[^"'\n]+)\3
    |"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`""",
    re.VERBOSE | re.DOTALL,
)
_SUFFIXES = (
    ".ts",
    ".tsx",
    ".d.ts",
    ".js",
    ".jsx",
    ".mts",
    ".cts",
    ".mjs",
    ".cjs",
    ".json",
    ".vue",
    ".svelte",
)
_TYPESCRIPT_FOR = {
    ".js": (".ts", ".tsx", ".d.ts"),
    ".jsx": (".tsx",),
    ".mjs": (".mts",),
    ".cjs": (".cts",),
}
_CONFIG_NAMES = ("tsconfig.json", "jsconfig.json")
_MAX_CONFIG_DEPTH = 10


def javascript_imports(content: str) -> list[tuple[str, int]]:
    line_starts = [match.end() for match in re.finditer("\n", content)]
    return [
        (specifier, bisect_right(line_starts, match.start()) + 1)
        for match in _TOKENS.finditer(content)
        if (specifier := match.group("static") or match.group("call"))
    ]


@dataclass
class _Aliases:
    paths: list[tuple[str, list[str]]] = field(default_factory=list)
    base_url: str | None = None


class JavaScriptResolver:
    def __init__(self, root: Path, files: list[Path]) -> None:
        self._root = root
        self._files = {path.as_posix(): path for path in files}
        self._workspaces = Workspaces(root, files)
        self._aliases: dict[Path, _Aliases] = {}

    def resolve(self, specifier: str, importer: Path) -> tuple[Path | None, bool]:
        specifier = re.split(r"[?]", specifier, maxsplit=1)[0]
        directory = importer.parent.as_posix()
        if specifier.startswith("."):
            return self._file(posixpath.join(directory, specifier)), True

        aliases = self._aliases_for(importer.parent)
        matched_alias = False
        for pattern, targets in aliases.paths:
            wildcard = _match_pattern(pattern, specifier)
            if wildcard is None:
                continue
            # A bare "*" pattern matches everything, so it proves nothing by itself.
            matched_alias = matched_alias or pattern != "*"
            for target in targets:
                found = self._file(target.replace("*", wildcard))
                if found:
                    return found, True
        if aliases.base_url is not None:
            found = self._file(posixpath.join(aliases.base_url, specifier))
            if found:
                return found, True
        package = self._workspaces.find(specifier, importer)
        if package:
            return self._package_file(*package), True
        if specifier.startswith("#"):
            return self._subpath_import(specifier, importer), True
        return None, matched_alias or specifier.startswith(("@/", "~/"))

    def _file(self, path: str) -> Path | None:
        path = posixpath.normpath(path)
        if path.startswith(("../", "/")):
            return None
        if path in self._files:
            return self._files[path]
        stem, extension = posixpath.splitext(path)
        candidates = [stem + suffix for suffix in _TYPESCRIPT_FOR.get(extension, ())]
        candidates.extend(path + suffix for suffix in _SUFFIXES)
        candidates.extend(
            posixpath.normpath(f"{path}/index{suffix}") for suffix in _SUFFIXES
        )
        return next(
            (self._files[item] for item in candidates if item in self._files), None
        )

    def _package_file(self, directory: Path, inner: str) -> Path | None:
        manifest = self._workspaces.manifests[directory]
        exports = manifest.get("exports")
        key = f"./{inner}" if inner else "."
        targets = _export_targets(exports, key)
        if not inner:
            targets.extend(
                value
                for name in ("source", "module", "main", "types")
                if isinstance(value := manifest.get(name), str)
            )
        for target in targets:
            found = self._declared_file(directory, target)
            if found:
                return found
        base = directory.as_posix()
        for path in (f"{base}/{inner}", f"{base}/src/{inner}"):
            found = self._file(path)
            if found:
                return found
        return None

    def _declared_file(self, directory: Path, target: str) -> Path | None:
        path = posixpath.normpath(posixpath.join(directory.as_posix(), target))
        found = self._file(path)
        if found:
            return found
        relative = Path(posixpath.normpath(target))
        for candidate in built_source_candidates(relative):
            found = self._files.get((directory / candidate).as_posix())
            if found:
                return found
        return None

    def _subpath_import(self, specifier: str, importer: Path) -> Path | None:
        for parent in importer.parents:
            manifest = self._workspaces.manifests.get(parent)
            if manifest is None:
                continue
            for target in _export_targets(manifest.get("imports"), specifier):
                found = self._declared_file(parent, target)
                if found:
                    return found
            return None
        return None

    def _aliases_for(self, directory: Path) -> _Aliases:
        if directory in self._aliases:
            return self._aliases[directory]
        config = next(
            (
                directory / name
                for name in _CONFIG_NAMES
                if (directory / name).as_posix() in self._files
            ),
            None,
        )
        if config:
            aliases = self._load_aliases(config)
        elif directory == directory.parent:
            aliases = _Aliases()
        else:
            aliases = self._aliases_for(directory.parent)
        self._aliases[directory] = aliases
        return aliases

    def _load_aliases(self, config: Path, depth: int = 0) -> _Aliases:
        aliases = _Aliases()
        if depth > _MAX_CONFIG_DEPTH:
            return aliases
        data = load_json(self._root, config)
        extends = data.get("extends")
        for parent in extends if isinstance(extends, list) else [extends]:
            if isinstance(parent, str):
                target = self._config_file(parent, config)
                if target:
                    inherited = self._load_aliases(target, depth + 1)
                    aliases.paths = inherited.paths or aliases.paths
                    aliases.base_url = inherited.base_url or aliases.base_url

        options = data.get("compilerOptions")
        options = options if isinstance(options, dict) else {}
        directory = config.parent.as_posix()
        base_url = options.get("baseUrl")
        if isinstance(base_url, str):
            aliases.base_url = posixpath.normpath(posixpath.join(directory, base_url))
        paths = options.get("paths")
        if isinstance(paths, dict):
            base = aliases.base_url or directory
            found = [
                (
                    pattern,
                    [posixpath.join(base, item) for item in targets if isinstance(item, str)],
                )
                for pattern, targets in paths.items()
                if isinstance(targets, list)
            ]
            # TypeScript prefers the pattern with the longest text before "*".
            aliases.paths = sorted(
                found, key=lambda item: -len(item[0].partition("*")[0])
            )

        references = data.get("references")
        if not aliases.paths and isinstance(references, list):
            for reference in references:
                path = reference.get("path") if isinstance(reference, dict) else None
                target = self._config_file(path, config) if isinstance(path, str) else None
                if target and target.parent == config.parent:
                    referenced = self._load_aliases(target, depth + 1)
                    aliases.paths.extend(referenced.paths)
                    aliases.base_url = aliases.base_url or referenced.base_url
        return aliases

    def _config_file(self, value: str, config: Path) -> Path | None:
        if value.startswith("."):
            path = posixpath.join(config.parent.as_posix(), value)
        else:
            package = self._workspaces.find(value, config)
            if package is None:
                return None
            path = posixpath.join(package[0].as_posix(), package[1])
        path = posixpath.normpath(path)
        for candidate in (path, f"{path}.json", f"{path}/tsconfig.json"):
            if candidate in self._files:
                return self._files[candidate]
        return None


def _match_pattern(pattern: str, value: str) -> str | None:
    """Return the text matched by "*", an empty string, or None."""
    prefix, star, suffix = pattern.partition("*")
    if not star:
        return "" if value == pattern else None
    if (
        len(value) >= len(prefix) + len(suffix)
        and value.startswith(prefix)
        and value.endswith(suffix)
    ):
        return value[len(prefix) : len(value) - len(suffix)]
    return None


def _export_targets(exports: object, key: str) -> list[str]:
    if isinstance(exports, dict) and any(
        isinstance(name, str) and name.startswith((".", "#")) for name in exports
    ):
        if key in exports:
            return _strings(exports[key])
        for pattern, value in sorted(exports.items(), key=lambda item: -len(item[0])):
            wildcard = _match_pattern(pattern, key) if "*" in pattern else None
            if wildcard is not None:
                return [item.replace("*", wildcard) for item in _strings(value)]
        return []
    return _strings(exports) if key == "." else []


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return [text for item in value for text in _strings(item)]
    return []
