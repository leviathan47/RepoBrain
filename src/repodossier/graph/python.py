import ast
import re
import warnings
from pathlib import Path
from typing import Iterator


# Used only when a file is not valid syntax for the running Python version.
_FALLBACK_IMPORT = re.compile(
    r"^[ \t]*(?:from[ \t]+(\.*[\w.]*)[ \t]+import[ \t]+(\w+)|import[ \t]+([\w.]+))",
    re.MULTILINE,
)
_PROJECT_FILES = {
    "manage.py",
    "Pipfile",
    "pyproject.toml",
    "requirements.txt",
    "setup.cfg",
    "setup.py",
}


def python_imports(content: str) -> list[tuple[str, int]]:
    """Return dotted names; ``from pkg import name`` becomes ``pkg.name``."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(content)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return _fallback_imports(content)
    found = []
    for node in _statements(tree):
        if isinstance(node, ast.Import):
            found.extend((alias.name, node.lineno) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            found.extend(
                (_from_import(node.level, node.module or "", alias.name), node.lineno)
                for alias in node.names
            )
    return sorted(found, key=lambda item: item[1])


def _statements(tree: ast.AST) -> Iterator[ast.AST]:
    """Visit statements only; imports cannot appear inside expressions."""
    pending = [tree]
    while pending:
        node = pending.pop()
        yield node
        for name in ("body", "orelse", "finalbody", "handlers", "cases"):
            children = getattr(node, name, None)
            if isinstance(children, list):
                pending.extend(children)


def _from_import(level: int, module: str, name: str) -> str:
    name = "" if name == "*" else name
    return "." * level + ".".join(part for part in (module, name) if part)


def _fallback_imports(content: str) -> list[tuple[str, int]]:
    found = []
    for match in _FALLBACK_IMPORT.finditer(content):
        module, name, plain = match.groups()
        if plain is None:
            stripped = module.lstrip(".")
            plain = _from_import(len(module) - len(stripped), stripped, name)
        found.append((plain, content.count("\n", 0, match.start()) + 1))
    return found


class PythonResolver:
    def __init__(self, files: list[Path]) -> None:
        self._files = {path.as_posix(): path for path in files}
        self._resolved: dict[tuple[Path, str], Path | None] = {}
        # Directories that hold importable top-level modules.
        self._roots = {Path(".")}
        self._roots.update(path.parent for path in files if path.name in _PROJECT_FILES)
        python_files = [path for path in files if path.suffix.lower() == ".py"]
        src_roots = {
            Path(*path.parts[: index + 1])
            for path in python_files
            for index, part in enumerate(path.parts[:-1])
            if part == "src"
        }
        self._roots |= src_roots
        self._src_modules: dict[str, set[tuple[Path, Path]]] = {}
        for path in python_files:
            module = path.parent if path.name == "__init__.py" else path.with_suffix("")
            for index, part in enumerate(module.parts[:-1]):
                if part == "src":
                    name = ".".join(module.parts[index + 1 :])
                    owner = Path(*module.parts[:index])
                    self._src_modules.setdefault(name, set()).add((owner, path))

    def resolve(self, specifier: str, importer: Path) -> tuple[Path | None, bool]:
        module = specifier.lstrip(".")
        level = len(specifier) - len(module)
        parts = module.split(".") if module else []
        if level:
            package = importer.parent.parts
            if level - 1 > len(package):
                return None, True
            base = Path(*package[: len(package) - level + 1])
            # ``from .core import name``: name may be a module or a value in core.
            target = self._module(base, parts)
            if target is None:
                target = self._module(base, parts[:-1])
            return target, True

        for size in range(len(parts), 0, -1):
            target = self._absolute(parts[:size], importer)
            if target is not None:
                # The last name may be a value, so one missing level is expected.
                # More than that means the imported module itself was not found.
                return (target if size >= len(parts) - 1 else None), True
        return None, False

    def _module(self, base: Path, parts: list[str]) -> Path | None:
        prefix = "" if base == Path(".") else f"{base.as_posix()}/"
        name = "/".join(parts)
        found = self._files.get(f"{prefix}{name}.py") if parts else None
        return found or self._files.get(
            f"{prefix}{name}/__init__.py" if parts else f"{prefix}__init__.py"
        )

    def _absolute(self, parts: list[str], importer: Path) -> Path | None:
        key = (importer.parent, ".".join(parts))
        if key not in self._resolved:
            self._resolved[key] = self._find_absolute(parts, importer.parent)
        return self._resolved[key]

    def _find_absolute(self, parts: list[str], directory: Path) -> Path | None:
        # Scripts outside a package can import the files beside them.
        if self._module(directory, []) is None:
            target = self._module(directory, parts)
            if target is not None:
                return target
        for parent in (directory, *directory.parents):
            for base in (parent, parent / "src"):
                if base in self._roots:
                    target = self._module(base, parts)
                    if target is not None:
                        return target
        # Without a shared project, only an unambiguous name is safe to count.
        candidates = self._src_modules.get(".".join(parts), set())
        if len(candidates) == 1:
            return next(iter(candidates))[1]
        return None
