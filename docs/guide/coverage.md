---
description: "Measure coverage with pytest-cov across all Python versions under pytest-uv: setup, the combined report for version-gated code, and non-editable installs."
---

# Coverage

pytest-cov works with `--python-versions`: every worker measures its own version and
the controller combines the data into one report.

## Setup

pytest-cov must be installed in the controller's `.venv` and in every worker
environment, so put it in a dependency group pytest-uv installs (`test` or `dev`):

```toml
[dependency-groups]
test = ["pytest-cov"]

[tool.coverage.run]
branch = true
source = ["mylib"]
```

```bash
uv run pytest --python-versions 3.12,3.13 --cov --cov-report=term-missing
```

A worker without pytest-cov fails to start with `unrecognized arguments: --cov`.

## Version-gated code

Code behind `sys.version_info` runs on some workers only. Each worker records the
branches it took, and the combined report counts a line as covered if any version ran
it:

```python
if sys.version_info >= (3, 13):
    def flavour():
        return "new"
else:
    def flavour():
        return "old"
```

```text
$ pytest --python-versions 3.13 --cov
TOTAL      10      3      4      2    64%

$ pytest --python-versions 3.12,3.13 --cov
TOTAL      10      0      4      0   100%
```

Use `--cov-fail-under` on the run with every version, not on a single one.

## Non-editable installs

With `sync-args = ["--no-editable"]` (or `install-args` without `-e`), each worker
imports your package from its own `site-packages`, so the report lists one copy per
version. Map them back to the source with
[`[tool.coverage.paths]`](https://coverage.readthedocs.io/en/latest/config.html#paths):

```toml
[tool.coverage.paths]
source = ["src/mylib", ".pytest-uv/*/lib/*/site-packages/mylib"]
```
