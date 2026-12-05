# Minimal uv project

`chunks` splits an iterable into fixed-size tuples. It supports Python 3.11, but
uses `itertools.batched` on 3.12 and newer, so each branch only runs on some
versions. pytest-uv runs the tests on all of them in one command.

```bash
cd examples/minimal
uv sync                                         # project .venv, with pytest-uv in the dev group
uv run pytest --python-versions 3.11,3.12,3.13  # every test, once per version
```

The first run creates `.pytest-uv/py3.11`, `.pytest-uv/py3.12` and `.pytest-uv/py3.13`.
Because the project has a `uv.lock`, each one is filled with
`uv sync --frozen --python <version>`: the same locked versions as your `.venv`,
including the `dev` group. Later runs reuse them until `pyproject.toml` or `uv.lock`
changes.

Versions that are not installed are downloaded by uv. To test whatever is installed
and allowed by `requires-python = ">=3.11"`, use `auto`:

```bash
uv python list --only-installed   # what auto chooses from
uv run pytest --python-versions auto
```

After changing dependencies, run `uv lock` (or `uv add ...`) so `uv.lock` matches
`pyproject.toml`; pytest-uv installs from the lock file as it is and does not update it.

In your own project, replace the `[tool.uv.sources]` table with:

```bash
uv add --dev pytest-uv
```
