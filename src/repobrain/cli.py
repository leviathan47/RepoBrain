import argparse
import logging
import sys
from pathlib import Path

from rich.console import Console

from repobrain import __version__
from repobrain.core.analyzer import analyze_repository
from repobrain.core.config import AnalysisConfig
from repobrain.core.logging_config import configure_logging
from repobrain.generators.reports import write_reports


logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="repobrain",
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
        help="Output directory (default: <repository>/repobrain-output).",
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
    return parser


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
                "repobrain-report.json",
                "repobrain-report.md",
                "repobrain-context.md",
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
        root = args.directory.expanduser().resolve()
        output_dir = (
            args.output.expanduser().resolve()
            if args.output is not None
            else root / "repobrain-output"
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
    except (OSError, ValueError) as error:
        logger.debug("Repository analysis failed", exc_info=True)
        console.print(f"[red]Error:[/red] {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main())