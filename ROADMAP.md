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

## Known follow-up work

- Expand framework, language-specific import, and manifest coverage based on
  real repository feedback.
- Improve secret detection for content-only credentials without copying
  source text into generated artifacts.
- Add performance benchmarks and streaming/summary modes for very large
  repositories.
- Consider structured configuration files and plugin interfaces only when
  concrete use cases justify them.
- Publish `repobrain-cli` to PyPI. CI builds the release artifacts and tests
  the wheel in a clean environment; no package has been published yet.
