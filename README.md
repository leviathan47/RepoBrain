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
- Shows what your changes can affect, with the import chain behind each result,
  imports broken by a deleted or moved file, and the tests to run first.
- Compares two reports to show what changed between scans.
- Lets a coding agent ask about the repository through a read-only MCP server.
- Runs entirely on the local machine. Source files are never executed or sent
  to an external service.

## Requirements and installation

Python 3.11 or newer is required. The PyPI package is named `repobrain-cli`
(from version 0.2.0); the command it installs is `repobrain`. The similarly
named `repo-brain` package is a different project.

```shell
pipx install repobrain-cli
# or, with uv
uv tool install repobrain-cli
# or, in an active virtual environment
python -m pip install repobrain-cli
```

Run it once without installing:

```shell
uvx --from repobrain-cli repobrain analyze .
```

Install the latest unreleased code from GitHub:

```shell
pipx install git+https://github.com/leviathan47/RepoBrain
```

### From a source checkout

On Windows:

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

### See what a change can affect

Run this inside a Git repository:

```shell
repobrain impact                      # changes you have not committed
repobrain impact --base main          # everything since your branch left main
repobrain impact --format tests       # only the paths of tests to run
```

The report lists broken imports, tests, entry points and files that import the
changed code, dependency changes, and files that usually change in the same
commits. Direct imports are facts; longer chains and shared history are only
signs of a possible effect. It compares the files on disk, so check out the
branch you want to examine.

To see the report on every pull request, add this workflow. It needs no secrets,
writes to the job summary, and never blocks a merge:

```yaml
name: change report
on: pull_request
permissions:
  contents: read
jobs:
  impact:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: leviathan47/RepoBrain@main
```

### Compare two scans

```shell
repobrain compare old/repobrain-report.json new/repobrain-report.json
```

### Connect a coding agent

`repobrain mcp` is a [Model Context Protocol](https://modelcontextprotocol.io)
server. The agent starts it and can then look up files, their imports and
importers, and the effect of the current changes. It only reads. For Claude Code:

```shell
claude mcp add repobrain -- repobrain mcp .
```

Other agents need the command `repobrain` with the arguments `mcp` and the path
of the repository.

A small test found no gain for an agent that searches well by itself; see
[ROADMAP.md](https://github.com/leviathan47/RepoBrain/blob/main/ROADMAP.md). RepoBrain itself sends nothing anywhere. The agent does send the answers it
receives, such as file paths, to its own AI provider.

### CLI commands

| Command | Purpose |
| --- | --- |
| `repobrain analyze [DIRECTORY]` | Analyze a repository and write reports. |
| `repobrain impact [DIRECTORY]` | Show what changes can affect and which tests to run. |
| `repobrain compare OLD NEW` | Compare two JSON reports. |
| `repobrain mcp [DIRECTORY]` | Serve a coding agent over standard input and output. |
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
- `impact` runs your installed `git` to read history. Hooks, filters, external
  diff tools and other programs named in the repository's own Git settings are
  switched off.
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
- `impact` follows imports, not behaviour. Changes that spread through an API,
  a database or configuration are not seen. When every test imports the whole
  package, most tests are listed, with the most relevant first. Paths inside
  `vi.mock()` or `jest.mock()` are not followed.
- Folders whose name suggests secrets, such as `credentials`, are skipped even
  when they hold ordinary code. Reports name them.
- Ruby entry points, and commands without a file extension, are not detected.
- Startup code quoted in a docstring or comment can still be reported as an
  entry point.
- Purpose summaries are intentionally conservative. RepoBrain does not copy
  README or source prose into AI context, so repositories with no recognizable
  stack may have an undetermined purpose.
- Content-only secrets in otherwise ordinary source/config files cannot be
  reliably identified. No automated secret scanner can guarantee detection.

## Contributing

See [CONTRIBUTING.md](https://github.com/leviathan47/RepoBrain/blob/main/CONTRIBUTING.md) for the development setup, tests, and
contribution workflow. The current release and remaining work are tracked in
[ROADMAP.md](https://github.com/leviathan47/RepoBrain/blob/main/ROADMAP.md).
