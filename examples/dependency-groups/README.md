# Dependency groups

`roman` converts integers to Roman numerals, with
[Hypothesis](https://hypothesis.readthedocs.io/) property tests. Its groups:

| Group  | Contents                                         | Needed in the per-version environments |
| ------ | ------------------------------------------------ | -------------------------------------- |
| `test` | pytest-uv, Hypothesis                            | yes                                    |
| `lint` | ruff                                             | no                                     |
| `dev`  | `test` and `lint` (uv installs `dev` by default) | no                                     |

`[tool.pytest-uv]` in `pyproject.toml` keeps the per-version environments to the
project and the `test` group, and lists the versions to test:

```toml
[tool.pytest-uv]
versions = ["3.11", "3.12", "3.13"]
sync-args = ["--no-default-groups", "--group", "test"]  # with uv.lock
install-args = ["-e", ".", "--group", "test"]           # without uv.lock
```

Run it:

```bash
cd examples/dependency-groups
uv sync
uv run pytest --python-versions declared
```

`sync-args` is passed to `uv sync --frozen` when `uv.lock` exists; `install-args` to
`uv pip install` when it does not. Delete `uv.lock` to try the second path. Either way,
pytest, pytest-xdist and pytest-uv are added to an environment that lacks them.

In your own project, replace the `[tool.uv.sources]` table with:

```bash
uv add --group test pytest-uv
```
