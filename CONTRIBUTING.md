# Contributing to RepoDossier

Thanks for helping improve RepoDossier. Contributions should preserve its
local-first privacy model: do not add network upload behavior, execute scanned
project code, or include repository file contents in generated reports.

## Development setup

Use Python 3.11 or newer:

```shell
python -m venv .venv
python -m pip install -e ".[dev]"
```

Activate `.venv` before running commands. On Windows, use
`.venv\Scripts\activate`; on macOS/Linux, use `source .venv/bin/activate`.

## Validation

Run the complete test suite from the repository root:

```shell
python -m pytest
```

Tests use temporary repositories and should not require network access. Symlink
tests skip when the current operating system or account does not permit
creating symlinks.

## Pull requests

- Keep changes focused and preserve existing public interfaces where practical.
- Add tests for behavior changes, including privacy and failure cases.
- Update README or roadmap documentation when user-visible behavior changes.
- Explain heuristic evidence and known limitations; do not claim inferred
  behavior is certain.
- Do not include credentials, generated reports from private repositories, or
  unrelated generated files.
