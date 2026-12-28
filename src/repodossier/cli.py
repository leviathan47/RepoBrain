import argparse
import json
import logging
import sys
from pathlib import Path

from rich.console import Console

from repodossier import __version__
from repodossier.compare import compare_reports, load_report
from repodossier.core.analyzer import analyze_repository
from repodossier.core.config import AnalysisConfig
from repodossier.core.logging_config import configure_logging
from repodossier.generators.changes import render_comparison, render_impact
from repodossier.generators.reports import write_reports
from repodossier.gitio import GitUnavailable
from repodossier.impact import analyze_impact
from repodossier.mcp import serve


logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="repodossier",
        description="Understand a repository locally and generate AI-ready context.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument("--verbose", action="store_true", help="Show detailed progress and warnings.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    analyze = subparsers.add_parser("analyze", help="Analyze a repository directory.")
    analyze.add_argument("directory", nargs="?", type=Path, default=Path("."))
    analyze.add_argument(
        "--output",
        type=Path,
        help="Output directory (default: <repository>/repodossier-output).",
    )
    analyze.add_argument(
        "--format",
        choices=("both", "json", "markdown"),
        default="both",
        help="Choose the main report format; context and supporting reports are always Markdown.",
    )
    analyze.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="PATTERN",
        help="Additional Git-ignore-style path to exclude; may be repeated.",
    )
    analyze.add_argument(
        "--max-file-size",
        type=int,
        default=1_000_000,
        metavar="BYTES",
        help="Skip files larger than this limit (default: 1000000).",
    )
    analyze.add_argument(
        "--max-important-files",
        type=int,
        default=25,
        metavar="COUNT",
        help="Maximum important files to include (default: 25).",
    )
    analyze.add_argument(
        "--max-context-chars",
        type=int,
        default=12_000,
        metavar="COUNT",
        help="Maximum AI-context characters (default: 12000).",
    )
    analyze.add_argument(
        "--max-tree-entries",
        type=int,
        default=500,
        metavar="COUNT",
        help="Maximum paths in the project-structure overview (default: 500).",
    )
    analyze.add_argument(
        "--verbose",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Show detailed progress and warnings.",
    )

    impact = subparsers.add_parser("impact", help="Show what your changes can affect and which tests to run.")
    impact.add_argument("directory", nargs="?", type=Path, default=Path("."))
    impact.add_argument(
        "--base",
        default="HEAD",
        metavar="REF",
        help="Branch or commit to compare with (default: HEAD, which shows uncommitted changes).",
    )
    impact.add_argument(
        "--format",
        choices=("markdown", "json", "tests"),
        default="markdown",
        help="'tests' prints only test paths, one on each line.",
    )
    impact.add_argument(
        "--max-depth", type=int, default=4, metavar="STEPS", help="How many import steps to follow (default: 4)."
    )
    _add_scan_options(impact)

    compare = subparsers.add_parser("compare", help="Compare two JSON reports of the same repository.")
    compare.add_argument("old", type=Path, help="Earlier repodossier-report.json.")
    compare.add_argument("new", type=Path, help="Later repodossier-report.json.")
    compare.add_argument("--format", choices=("markdown", "json"), default="markdown")

    server = subparsers.add_parser(
        "mcp", help="Let a coding agent query the repository over standard input and output."
    )
    server.add_argument("directory", nargs="?", type=Path, default=Path("."))
    _add_scan_options(server)
    return parser


def _add_scan_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="PATTERN",
        help="Additional Git-ignore-style path to exclude; may be repeated.",
    )
    parser.add_argument(
        "--verbose", action="store_true", default=argparse.SUPPRESS, help="Show detailed progress and warnings."
    )


def _print(text: str) -> None:
    # Windows consoles may not use UTF-8, and paths can hold any character.
    sys.stdout.buffer.write(text.encode("utf-8"))
    sys.stdout.buffer.flush()


def _run_query(args: argparse.Namespace) -> int:
    """Run the commands that print to standard output instead of writing files."""
    if args.command == "compare":
        result = compare_reports(load_report(args.old), load_report(args.new))
        _print(render_comparison(result) if args.format == "markdown" else _json(result))
        return 0
    root = args.directory.expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"Not a directory: {root}")
    config = AnalysisConfig(exclude=("/repodossier-output/", *args.exclude))
    if args.command == "mcp":
        serve(root, sys.stdin.buffer, sys.stdout.buffer, config)
        return 0
    result = analyze_impact(root, args.base, config, args.max_depth)
    if args.format == "tests":
        _print("".join(f"{item['path']}\n" for item in result["tests"]))
    else:
        _print(render_impact(result) if args.format == "markdown" else _json(result))
    return 0


def _json(value: dict) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def _exclude_output_directory(
    root: Path,
    output_dir: Path,
    patterns: list[str],
) -> tuple[str, ...]:
    try:
        relative_output = output_dir.relative_to(root)
    except ValueError:
        return tuple(patterns)
    if relative_output == Path("."):
        patterns.extend(
            (
                "repodossier-report.json",
                "repodossier-report.md",
                "repodossier-context.md",
                "project-structure.md",
                "important-files.md",
                "dependencies.md",
            )
        )
    else:
        patterns.append(relative_output.as_posix().rstrip("/") + "/")
    return tuple(patterns)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(args.verbose)
    console = Console(stderr=True)

    try:
        if args.command != "analyze":
            return _run_query(args)
        root = args.directory.expanduser().resolve()
        output_dir = (
            args.output.expanduser().resolve()
            if args.output is not None
            else root / "repodossier-output"
        )
        config = AnalysisConfig(
            max_file_size=args.max_file_size,
            exclude=_exclude_output_directory(root, output_dir, list(args.exclude)),
            max_important_files=args.max_important_files,
            max_context_chars=args.max_context_chars,
            max_tree_entries=args.max_tree_entries,
        )
        console.print(f"Analyzing [bold]{root.name or 'repository'}[/bold] locally...")
        with console.status("Scanning and analyzing repository..."):
            report = analyze_repository(root, config)
        with console.status("Generating reports..."):
            outputs = write_reports(
                report,
                output_dir,
                output_format=args.format,
                max_context_chars=config.max_context_chars,
            )
        console.print(
            f"[green]Analysis complete:[/green] "
            f"{report['summary']['files_scanned']} files scanned."
        )
        console.print(f"Reports written to [bold]{output_dir}[/bold]:")
        for path in outputs:
            console.print(f"  - {path.name}")
        return 0
    except (OSError, ValueError, GitUnavailable) as error:
        logger.debug("Repository analysis failed", exc_info=True)
        console.print(f"[red]Error:[/red] {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main())