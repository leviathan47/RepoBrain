from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from repodossier.analyzers.source_utils import read_source_file
from repodossier.graph.javascript import JavaScriptResolver, javascript_imports
from repodossier.graph.python import PythonResolver, python_imports


_JAVASCRIPT_SUFFIXES = {
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".mjs",
    ".cjs",
    ".mts",
    ".cts",
}
_MAX_EXAMPLES = 20


@dataclass(frozen=True)
class ImportEdge:
    source: Path
    target: Path
    line: int


@dataclass(frozen=True)
class UnresolvedImport:
    source: Path
    specifier: str
    line: int


@dataclass
class ImportGraph:
    """Imports between repository files.

    An import counts as local when its form or the project configuration says it
    points inside the repository. Imports of external packages are not recorded.
    """

    edges: list[ImportEdge] = field(default_factory=list)
    unresolved: list[UnresolvedImport] = field(default_factory=list)
    resolved_count: int = 0

    def summary(self) -> dict:
        total = self.resolved_count + len(self.unresolved)
        return {
            "local_imports": total,
            "resolved": self.resolved_count,
            "unresolved": len(self.unresolved),
            "coverage": round(self.resolved_count / total, 4) if total else None,
            "unresolved_examples": [
                {
                    "path": item.source.as_posix(),
                    "line": item.line,
                    "import": item.specifier,
                }
                for item in self.unresolved[:_MAX_EXAMPLES]
            ],
        }


def build_import_graph(
    root: Path,
    files: Iterable[Path],
    *,
    missing: Iterable[Path] = (),
    only: Iterable[Path] | None = None,
) -> ImportGraph:
    """Read imports and match them to files.

    ``missing`` names files that no longer exist but may still be imported.
    ``only`` limits which files are read.
    """
    root = Path(root).resolve()
    file_paths = sorted({Path(path) for path in files})
    known = sorted({*file_paths, *missing})
    python = PythonResolver(known)
    javascript = JavaScriptResolver(root, known)
    if only is not None:
        wanted = set(only)
        file_paths = [path for path in file_paths if path in wanted]
    graph = ImportGraph()

    for source in file_paths:
        suffix = source.suffix.lower()
        if suffix == ".py":
            extract, resolver = python_imports, python
        elif suffix in _JAVASCRIPT_SUFFIXES:
            extract, resolver = javascript_imports, javascript
        else:
            continue
        content = read_source_file(root, source)
        if content is None:
            continue
        seen = set()
        for specifier, line in extract(content):
            target, is_local = resolver.resolve(specifier, source)
            if target is not None:
                graph.resolved_count += 1
                if target != source and target not in seen:
                    seen.add(target)
                    graph.edges.append(ImportEdge(source, target, line))
            elif is_local:
                graph.unresolved.append(UnresolvedImport(source, specifier, line))
    return graph
