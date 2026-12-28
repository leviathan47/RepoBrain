# RepoBrain roadmap

## MVP foundation — implemented

- [x] Python 3.11+ package metadata and `repobrain` command.
- [x] Local repository inventory with `.gitignore`, explicit excludes, file
  size limits, inaccessible-path handling, and symlink avoidance.
- [x] Language and common dependency-manifest detection.
- [x] Framework/library, entry-point, architecture, and file-importance
  signals with explicit evidence.
- [x] JSON/Markdown reports, project structure, important-file summary, and
  concise coding-agent context.
- [x] Local-first privacy defaults, secret-path exclusions, and no code
  execution/network access.
- [x] Automated tests, user documentation, and cross-platform CI workflow.
- [x] Local validation on Windows / Python 3.11: 48 passed; 2 symlink tests
  skipped because this account cannot create symlinks.

## After 0.1.0 — implemented

- [x] Change impact with evidence for each result, and a GitHub Action for it.
- [x] Comparison of two reports.
- [x] Read-only MCP server for coding agents.

`benchmarks/tests_found.py` replays past commits that changed both code and
tests, using only the code change and the history before it. On `httpx` and
`pinia` (100 commits, 176 changed tests), which were not used while building the
feature, 81% of those tests were listed and 70% were in the first 20. Matching
by name alone finds 30%. A naming pattern and a threshold were adjusted
afterwards, so later runs on these two repositories are not independent.

## Known follow-up work

- Expand framework, language-specific import, and manifest coverage based on
  real repository feedback.
- Improve secret detection for content-only credentials without copying
  source text into generated artifacts.
- Compare a coding agent with and without the generated context.
- Extend `benchmarks/run.py` and add streaming/summary modes for very large
  repositories.
- Consider structured configuration files and plugin interfaces only when
  concrete use cases justify them.
- Validate release artifacts in a clean environment before publishing to
  PyPI; no package has been published.
