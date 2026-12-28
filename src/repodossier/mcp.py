"""A read-only Model Context Protocol server for coding agents.

It speaks JSON-RPC over standard input and output, one message per line, and
serves both the 2026-07-28 protocol and earlier ones that start with
``initialize``. It never opens a network connection.
"""

import json
import time
from collections import defaultdict
from pathlib import Path
from typing import BinaryIO

from repodossier import __version__
from repodossier.core.analyzer import analyze_repository
from repodossier.core.config import AnalysisConfig
from repodossier.generators.changes import render_impact
from repodossier.generators.reports import render_context
from repodossier.gitio import GitUnavailable
from repodossier.graph.imports import build_import_graph
from repodossier.impact import analyze_impact, select_tests, trace_dependents, unread_folders


MODERN_VERSIONS = ("2026-07-28",)
LEGACY_VERSIONS = ("2025-11-25", "2025-06-18", "2024-11-05")
_VERSION_KEY = "io.modelcontextprotocol/protocolVersion"
_MAX_AGE_SECONDS = 30
_LIMIT = 50


def _schema(required: tuple[str, ...] = (), **properties: str) -> dict:
    return {
        "type": "object",
        "properties": {name: {"type": "string", "description": text} for name, text in properties.items()},
        "required": list(required),
        "additionalProperties": False,
    }


_READ_ONLY = {"readOnlyHint": True, "openWorldHint": False}
TOOLS = [
    {
        "name": "repository_overview",
        "title": "Repository overview",
        "description": "Languages, frameworks, entry points and the most important files. Call this first.",
        "inputSchema": _schema(),
        "annotations": _READ_ONLY,
    },
    {
        "name": "find_files",
        "title": "Find files",
        "description": "Files whose path contains every given word, those with the most importers first.",
        "inputSchema": _schema(("words",), words="Words separated by spaces, such as 'billing invoice'."),
        "annotations": _READ_ONLY,
    },
    {
        "name": "file_connections",
        "title": "File connections",
        "description": "What a file imports, what imports it (with line numbers) and which tests reach it. "
        "Python, JavaScript and TypeScript only.",
        "inputSchema": _schema(("path",), path="File path from the repository's top folder."),
        "annotations": _READ_ONLY,
    },
    {
        "name": "change_impact",
        "title": "Change impact",
        "description": "What the current changes can affect: broken imports, tests to run, dependent files "
        "and dependency changes.",
        "inputSchema": _schema(base="Branch or commit to compare with. Leave out for uncommitted changes."),
        "annotations": _READ_ONLY,
    },
]


class ToolError(Exception):
    """A problem the agent can read and correct."""


class Server:
    def __init__(self, root: Path, config: AnalysisConfig | None = None) -> None:
        self.root = Path(root).resolve()
        self.config = config or AnalysisConfig()
        self._read_at = 0.0
        self._state: tuple | None = None

    def handle(self, message: object) -> dict | None:
        """Answer one message, or return None when it needs no answer."""
        if not isinstance(message, dict) or not isinstance(message.get("method"), str):
            if isinstance(message, dict) and ("result" in message or "error" in message):
                return None
            return _error(None, -32600, "Invalid request")
        if "id" not in message:
            return None
        identifier, method = message["id"], message["method"]
        params = message.get("params") or {}
        if not isinstance(params, dict):
            return _error(identifier, -32602, "Parameters must be an object")
        meta = params.get("_meta")
        version = meta.get(_VERSION_KEY) if isinstance(meta, dict) else None
        if version is not None and version not in MODERN_VERSIONS:
            return _error(identifier, -32022, "Unsupported protocol version", {
                "supported": [*MODERN_VERSIONS, *LEGACY_VERSIONS], "requested": version,
            })

        cache = {}
        if method == "initialize":
            asked = params.get("protocolVersion")
            result = {
                "protocolVersion": asked if asked in LEGACY_VERSIONS else LEGACY_VERSIONS[0],
                "capabilities": {"tools": {}},
                "serverInfo": _server_info(),
            }
        elif method == "server/discover":
            result = {
                "supportedVersions": list(MODERN_VERSIONS), "capabilities": {"tools": {}},
                "_meta": {"io.modelcontextprotocol/serverInfo": _server_info()},
            }
            cache = {"ttlMs": 3_600_000, "cacheScope": "public"}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
            cache = {"ttlMs": 3_600_000, "cacheScope": "public"}
        elif method == "tools/call":
            tool = next((item for item in TOOLS if item["name"] == params.get("name")), None)
            if tool is None:
                return _error(identifier, -32602, f"Unknown tool: {params.get('name')}")
            result = self._call(tool, params.get("arguments") or {})
        else:
            return _error(identifier, -32601, f"Unknown method: {method}")
        if version is not None or method == "server/discover":
            result = {"resultType": "complete", **result, **cache}
        return {"jsonrpc": "2.0", "id": identifier, "result": result}

    def _call(self, tool: dict, arguments: object) -> dict:
        try:
            schema = tool["inputSchema"]
            if (
                not isinstance(arguments, dict)
                or arguments.keys() - schema["properties"].keys()
                or any(not str(arguments.get(name, "")).strip() for name in schema["required"])
                or any(not isinstance(value, str) for value in arguments.values())
            ):
                raise ToolError(f"Expected text values for: {', '.join(schema['properties']) or 'nothing'}.")
            text = getattr(self, f"_{tool['name']}")(**arguments)
            return {"content": [{"type": "text", "text": text}], "isError": False}
        except (ToolError, GitUnavailable, OSError, ValueError) as error:
            return {"content": [{"type": "text", "text": str(error)}], "isError": True}

    def _analysis(self) -> tuple:
        # An agent edits files between calls, so do not keep an old answer for long.
        if self._state is None or time.monotonic() - self._read_at > _MAX_AGE_SECONDS:
            report = analyze_repository(self.root, self.config)
            graph = build_import_graph(self.root, [Path(name) for name in report["files"]])
            self._state = report, graph
            self._read_at = time.monotonic()
        return self._state

    def _repository_overview(self) -> str:
        return render_context(self._analysis()[0], self.config.max_context_chars)

    def _find_files(self, words: str) -> str:
        report, graph = self._analysis()
        importers = defaultdict(int)
        for edge in graph.edges:
            importers[edge.target.as_posix()] += 1
        wanted = words.lower().split()
        found = [name for name in report["files"] if all(word in name.lower() for word in wanted)]
        found.sort(key=lambda name: (-importers[name], name))
        lines = [f"{name} (imported by {importers[name]})" if importers[name] else name for name in found]
        return _lines(lines) or "No file path contains all of those words."

    def _file_connections(self, path: str) -> str:
        report, graph = self._analysis()
        name = path.replace("\\", "/").removeprefix("./")
        if name not in set(report["files"]):
            raise ToolError(f"{path} is not a file that RepoDossier read. Use find_files to look for it.")
        target = Path(name)
        affected = trace_dependents(graph, [target], max_depth=3)
        tests, _ = select_tests([Path(item) for item in report["files"]], [target], affected)
        parts = [
            ("Imports", [f"{e.target.as_posix()} (line {e.line})" for e in graph.edges if e.source == target]),
            ("Imported by", [f"{e.source.as_posix()} (line {e.line})" for e in graph.edges if e.target == target]),
            ("Tests", [f"{item['path']} ({item['reason']})" for item in tests]),
            ("Local imports not matched to a file",
             [f"{u.specifier} (line {u.line})" for u in graph.unresolved if u.source == target]),
        ]
        text = "\n\n".join(f"{title}:\n{_lines(items) or 'None found'}" for title, items in parts)
        folders = report["excluded_paths"]["secret_like_directories"]
        note = f"\n\n{unread_folders(folders)}" if folders else ""
        return f"{text}\n\nFiles within 3 import steps: {len(affected)}{note}"

    def _change_impact(self, base: str = "HEAD") -> str:
        return render_impact(analyze_impact(self.root, base or "HEAD", self.config))


def serve(root: Path, source: BinaryIO, target: BinaryIO, config: AnalysisConfig | None = None) -> None:
    server = Server(root, config)
    for line in source:
        if not line.strip():
            continue
        try:
            answer = server.handle(json.loads(line))
        except (ValueError, RecursionError):
            answer = _error(None, -32700, "The message is not valid JSON")
        if answer is not None:
            target.write(json.dumps(answer, ensure_ascii=False).encode("utf-8") + b"\n")
            target.flush()


def _server_info() -> dict:
    return {"name": "repodossier", "version": __version__}


def _error(identifier: object, code: int, message: str, data: dict | None = None) -> dict:
    error = {"code": code, "message": message}
    if data:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": identifier, "error": error}


def _lines(items: list[str]) -> str:
    more = [f"{len(items) - _LIMIT} more"] if len(items) > _LIMIT else []
    return "\n".join(items[:_LIMIT] + more)
