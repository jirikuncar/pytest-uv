---
description: "Test every Python version with and without the project's optional dependencies using pytest-uv --extras, and write tests that depend on an extra."
---

# Extras

A library with optional dependencies should work with and without them.
`--extras` multiplies the version matrix by sets of extras: each version and set gets
its own environment and worker, and every test runs on each.

```toml
[project.optional-dependencies]
postgres = ["psycopg"]
redis = ["redis"]
```

```bash
uv run pytest --python-versions 3.12,3.13 --extras=-,postgres,postgres+redis
```

That is six workers: `3.12`, `3.12+postgres`, `3.12+postgres+redis` and the same for
3.13. `-` is the set without extras, and `+` joins extras within a set. The report
header lists each environment, and they live in `.pytest-uv/py3.12+postgres` and so on.

To keep the sets in `pyproject.toml`:

```toml
[tool.pytest-uv]
extras = [[], ["postgres"], ["postgres", "redis"]]
```

```bash
uv run pytest --python-versions declared --extras declared
```

## How extras are installed

With `uv.lock`, each environment is synced with `--extra <name>` for every extra in
its set, so extras that `[tool.uv] conflicts` keeps apart can still be tested.
Without a lockfile, the extras join the default editable install
(`-e .[test,postgres]`). Custom [`install-args`](../reference/configuration.md#install-args)
cannot take `--extras`.

## Tests that need an extra

Skip a test when its optional dependency is missing; this works without pytest-uv too:

```python
import pytest


def test_postgres_backend():
    psycopg = pytest.importorskip("psycopg")
    ...
```

The `python_extras` fixture is the set the current worker was built with, such as
`("postgres",)`, `()` without extras, or `None` without `--python-versions`. Use it to
check that the code behaves correctly when an extra is missing:

```python
import pytest

from mylib import backends


def test_missing_postgres_is_reported(python_extras):
    if python_extras is None or "postgres" in python_extras:
        pytest.skip("needs an environment without the postgres extra")
    with pytest.raises(ImportError, match="pip install mylib\\[postgres\\]"):
        backends.load("postgres")
```
