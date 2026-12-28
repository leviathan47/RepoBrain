# RepoDossier roadmap

## MVP foundation — implemented

- [x] Python 3.11+ package metadata and `repodossier` command.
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

### Does it help a coding agent?

Not in the first small test. Six Claude Haiku agents got the same two questions
about uncommitted changes in cal.com (about 7,700 files): which imports broke,
and which tests reach a changed file. Three also had `repodossier impact`.

| | Without | With |
| --- | ---: | ---: |
| Fully correct answers | 3 of 3 | 3 of 3 |
| Average tool calls | 6.0 | 8.3 |
| Average tokens | 83,800 | 83,400 |
| Average time | 53 s | 64 s |

The agents checked RepoDossier's answer with their own search, so it saved
nothing. RepoDossier alone found all 12 files with broken imports, and 7 of the 9
tests. Six runs on one repository cannot show small differences.

## Known follow-up work

- Expand framework, language-specific import, and manifest coverage based on
  real repository feedback.
- Improve secret detection for content-only credentials without copying
  source text into generated artifacts.
- Decide whether to read source files in folders whose name suggests secrets.
  All three test agents that used RepoDossier found links missing because it
  skipped a `credentials` folder of ordinary code.
- Repeat the coding-agent test below with harder tasks and other agents.
- Extend `benchmarks/run.py` and add streaming/summary modes for very large
  repositories.
- Consider structured configuration files and plugin interfaces only when
  concrete use cases justify them.
- Publish `repodossier` to PyPI. CI builds the release artifacts and tests
  the wheel in a clean environment; no package has been published yet.
