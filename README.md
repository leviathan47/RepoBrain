# RepoBrain

**Your codebase. Understood.**

RepoBrain is a local-first codebase intelligence tool. Point it at a software
repository to get a structured inventory, dependency and framework signals,
likely entry points, architecture clues, important files, and concise context
for a coding agent. It works without an AI API key and does not upload source
code.

## Features

- Scans repository files and directories without following symlinks.
- Respects root and nested `.gitignore` rules; also ignores common virtual
  environments, build output, package caches, and Git internals.
- Detects languages, manifests, configuration files, and likely secret files.
- Analyzes supported dependency manifests and identifies selected frameworks
  and major libraries.
- Finds likely application entry points using filenames, static evidence in
  source files, `package.json` start scripts and commands, and `pyproject.toml`
  scripts, including nested packages. Entry points in tests, examples and
  fixtures are marked and listed last.
- Follows local imports in Python, JavaScript and TypeScript, including
  workspace packages and `tsconfig.json` aliases, and reports how many it could
  not match to a file.
- Reports architecture signals such as source modules, layers, routes, tests,
  database indicators, and infrastructure files.
- Scores important files with a transparent, deterministic scoring model.
- Generates Markdown and JSON reports plus a compact AI-ready context file.
- Runs entirely on the local machine. Source files are never executed or sent
  to an external service.

## Requirements and installation

Python 3.11 or newer is required.

```powershell
python -m venv .venv
.venv\Scripts\activate
python -m pip install .
```

On macOS or Linux:

```shell
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
```

For development and tests:

```shell
python -m pip install -e ".[dev]"
python -m pytest
```

The `repobrain` executable is installed by the package. You can also run it as
`python -m repobrain`.

## Usage

Analyze the current directory (reports go to `./repobrain-output`):

```shell
repobrain analyze .
```

Analyze another repository and choose an output directory:

```shell
repobrain analyze C:\work\my-project --output C:\reports\my-project
repobrain analyze ./my-project --output ./analysis
```

Choose the main report format and tune scan/output limits:

```shell
repobrain analyze . --format json
repobrain analyze . --format markdown
repobrain analyze . --exclude "fixtures/**" --exclude "*.generated.*"
repobrain analyze . --max-file-size 2000000 --max-important-files 40
repobrain analyze . --max-context-chars 8000 --max-tree-entries 300
repobrain analyze . --verbose
repobrain --help
repobrain --version
```

`--format both` is the default. `json` or `markdown` selects the main report
file; the AI context and supporting Markdown summaries are always generated.
The output directory is excluded from the scan when it is inside the target
repository.

### CLI commands

| Command | Purpose |
| --- | --- |
| `repobrain analyze [DIRECTORY]` | Analyze a repository and write reports. |
| `repobrain analyze --help` | Show analyze options. |
| `repobrain --help` | Show top-level CLI help. |
| `repobrain --version` | Print the installed RepoBrain version. |

Useful `analyze` options:

| Option | Default | Purpose |
| --- | --- | --- |
| `--output PATH` | `<DIRECTORY>/repobrain-output` | Choose the report directory. |
| `--format {both,json,markdown}` | `both` | Select the main report format. |
| `--exclude PATTERN` | None | Add a repeatable Git-ignore-style exclusion. |
| `--max-file-size BYTES` | `1000000` | Skip larger files. |
| `--max-important-files COUNT` | `25` | Limit the important-file list. |
| `--max-context-chars COUNT` | `12000` | Limit AI-context length. |
| `--max-tree-entries COUNT` | `500` | Limit project-structure entries. |
| `--verbose` | Disabled | Show detailed scan warnings and progress. |

Generated files:

- `repobrain-report.json` (when JSON is selected)
- `repobrain-report.md` (when Markdown is selected)
- `repobrain-context.md`
- `project-structure.md`
- `important-files.md`
- `dependencies.md`

### Example output

The exact results depend on a repository. A generated report can include
signals like:

```text
Languages: Python (18 files), TOML (2 files)
Frameworks: FastAPI
Likely entry point: src/service/main.py (67% confidence)
Important file: src/service/main.py (55/100)
  - Likely application entry point
  - Analyzable source file
  - Located in a conventional source directory
```

Scores and entry points are heuristics with evidence; they are not claims of
complete runtime understanding.

## Dependency support

RepoBrain recognizes `requirements*.txt`, `pyproject.toml` (PEP 621, Poetry,
and PDM sections), `Pipfile`, `package.json`, `Cargo.toml`, `go.mod`, `Gemfile`,
`composer.json`, `pom.xml`, and common Groovy/Kotlin Gradle files. Manifest
parsing is static: package lifecycle scripts and build files are never run.

Framework/library catalogs are intentionally selective. An unrecognized
dependency is still listed when the manifest format is supported.

## Privacy and security

- Analysis runs locally; RepoBrain has no network client and requires no API
  key.
- Scanned code, build scripts, and package lifecycle scripts are never
  executed.
- Symlinks are skipped, preventing traversal to content outside the selected
  repository.
- `.gitignore` rules, explicit `--exclude` patterns, and a default 1 MB file
  limit are applied. An unreadable or oversized ignore file causes that
  directory's contents to be skipped rather than analyzed without its rules.
- Likely secret files and secret directories (for example `.env`, private-key
  files, `.ssh`, and `.aws`) are excluded before content analysis. Credentials
  in dependency metadata are redacted from generated reports.
- Reports contain paths and static structural findings, not copied source
  contents. The paths of excluded secret-like files are listed so you can see
  what was skipped; their contents are never read. The selected repository's absolute path is not written into the
  reports.

Filename-based secret detection is necessarily heuristic: a credential hidden
inside a generically named file may not be recognized. Keep secrets out of
repositories and review generated reports before sharing them.

## Limitations

- Architecture, entry points, frameworks, and importance scores use static
  heuristics and do not model runtime behavior, dynamic imports, reflection,
  generated code, or every framework convention.
- Dependency support covers common manifest formats but not every ecosystem,
  workspace layout, or conditional dependency declaration.
- Imports are followed for Python, JavaScript and TypeScript only. Generated
  files, aliases defined only in bundler settings, and dynamic import paths are
  not followed. Imports recognized as local but not matched are counted in the
  report as unresolved. Other languages receive filename, manifest, and
  directory-based scoring only.
- Ruby entry points, and commands without a file extension, are not detected.
- Startup code quoted in a docstring or comment can still be reported as an
  entry point.
- Purpose summaries are intentionally conservative. RepoBrain does not copy
  README or source prose into AI context, so repositories with no recognizable
  stack may have an undetermined purpose.
- Content-only secrets in otherwise ordinary source/config files cannot be
  reliably identified. No automated secret scanner can guarantee detection.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for the development setup, tests, and
contribution workflow. The current release and remaining work are tracked in
[ROADMAP.md](ROADMAP.md).
