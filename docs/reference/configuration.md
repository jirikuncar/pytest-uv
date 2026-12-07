---
description: "Reference for every [tool.pytest-uv] setting in pyproject.toml: versions, extras, deps, venv-dir, sync-args and install-args."
---

# Configuration

pytest-uv reads `[tool.pytest-uv]` from the `pyproject.toml` in pytest's rootdir. Every
key is optional; a value of the wrong type stops pytest with a usage error.

```toml
[tool.pytest-uv]
versions = ["3.11", "3.12", "3.13", "3.14"]
extras = [[], ["postgres"]]
deps = { django = ["4.2", "5.2"] }
venv-dir = ".pytest-uv"
sync-args = ["--no-default-groups", "--group", "test"]
install-args = ["-e", ".", "--group", "test"]
```

| Key                             | Type            | Default                   | Used by                      |
| ------------------------------- | --------------- | ------------------------- | ---------------------------- |
| [`versions`](#versions)         | list of strings | none                      | `--python-versions declared` |
| [`extras`](#extras)             | list of lists   | none                      | `--extras declared`          |
| [`deps`](#deps)                 | table of lists  | none                      | `--deps declared`            |
| [`venv-dir`](#venv-dir)         | string          | `".pytest-uv"`            | all modes                    |
| [`sync-args`](#sync-args)       | list of strings | `[]`                      | projects with `uv.lock`      |
| [`install-args`](#install-args) | list of strings | `["-e", "."]` plus groups | projects without `uv.lock`   |

Changing `sync-args` or `install-args` rebuilds the environments on the next run.

## `versions`

The minor versions that `--python-versions declared` tests.

```toml
[tool.pytest-uv]
versions = ["3.11", "3.12", "3.13", "3.14"]
```

Required for `declared`; ignored by the other modes.

## `extras`

The extras sets that `--extras declared` tests each version with; `[]` is the set
without extras. See [Extras](../guide/extras.md).

```toml
[tool.pytest-uv]
extras = [[], ["postgres"], ["postgres", "redis"]]
```

## `deps`

The dependency versions that `--deps declared` tests each version with; every package
multiplies the matrix. Values follow `--deps`: `"4.2"` means `==4.2.*`, anything else is
one specifier clause such as `">=2.11"`. See [Dependency versions](../guide/dependencies.md).

```toml
[tool.pytest-uv]
deps = { django = ["4.2", "5.2"], pydantic = ["2.5", ">=2.11"] }
```

## `venv-dir`

Where the per-version environments live, relative to pytest's rootdir. Each version
uses `<venv-dir>/py<version>`.

```toml
[tool.pytest-uv]
venv-dir = ".cache/pytest-uv"
```

pytest-uv writes a `.gitignore` containing `*` into the directory, so git ignores it.

## `sync-args`

Extra arguments for `uv sync`, used when `uv.lock` exists. pytest-uv runs, for each
version:

```bash
UV_PROJECT_ENVIRONMENT=<venv-dir>/py<version> uv sync --frozen --python <version> <sync-args>
```

The default, `[]`, installs what `uv sync` installs: the project, its dependencies
and uv's default groups (`dev`). Common values:

```toml
[tool.pytest-uv]
sync-args = ["--no-default-groups", "--group", "test"]  # only the test group
# sync-args = ["--all-extras"]                         # every optional dependency
# sync-args = ["--extra", "postgres"]                  # one extra
```

See [`uv sync`](https://docs.astral.sh/uv/reference/cli/#uv-sync) for every option.

## `install-args`

Arguments for `uv pip install`, used when there is no `uv.lock`. pytest-uv runs, for
each version:

```bash
uv venv --clear --python <version> <venv-dir>/py<version>
uv pip install --python <venv-dir>/py<version>/bin/python <install-args>
```

The default installs the project in editable mode (`-e .`, or `-e .[test]` when the
project defines a `test` extra) and adds `--group test` and `--group dev` for each of
those dependency groups that `pyproject.toml` defines.

```toml
[tool.pytest-uv]
install-args = ["-e", ".[test]"]                            # an extra
# install-args = ["-e", ".", "-r", "requirements-test.txt"]  # a requirements file
```

With `--extras`, the extras are added to the editable install
(`-e .[test,postgres]`). Custom `install-args` cannot take `--extras`; name the extras
in them instead, or add a `uv.lock`.

In both modes, pytest, pytest-xdist and pytest-uv are installed afterwards if the
environment lacks them.
