---
description: "Reference for the pytest-uv command-line option --python-versions: its values, how it sets up pytest-xdist, and the options it cannot be combined with."
---

# Command line

pytest-uv adds one option to pytest. It appears under `Multi-version testing with uv`
in `pytest --help`.

## `--python-versions`

```text
--python-versions=VERSIONS
```

| Value            | Meaning                                                                           |
| ---------------- | --------------------------------------------------------------------------------- |
| `3.11,3.12,3.13` | These minor versions, comma-separated. Missing interpreters are downloaded by uv. |
| `declared`       | The versions in [`[tool.pytest-uv] versions`](configuration.md#versions).         |
| `auto`           | Each installed final CPython release that satisfies `[project] requires-python`.  |

See [Choosing versions](../guide/versions.md) for when to use which.

Without the option, pytest-uv does nothing.

## What it sets for pytest-xdist

With `--python-versions`, pytest-uv configures xdist itself:

| xdist option | Value                                                             |
| ------------ | ----------------------------------------------------------------- |
| `--tx`       | One `popen//python=<venv-dir>/py<version>/bin/python` per version |
| `--dist`     | `each`: every test runs on every worker, so once per version      |

## Options it cannot be combined with

| Option                     | Why                                                                                                                              |
| -------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `-n`, `--numprocesses`     | Each version gets exactly one worker. To spread one version's tests over CPUs, run `pytest -n auto` without `--python-versions`. |
| `--dist` other than `each` | `load`, `loadscope` and the other modes split tests between workers, so each test would run on one version only.                 |
| `--tx`                     | pytest-uv builds the worker specs and replaces any given.                                                                        |
| `--pdb`                    | Disabled by xdist; see [Debugging failures](../guide/debugging.md#step-through-with-pdb-or-breakpoint).                          |

Passing `-n` or a `--dist` other than `each` together with `--python-versions` stops
pytest with a usage error (exit code 4).

## Exit codes

pytest's usual [exit codes](https://docs.pytest.org/en/stable/reference/exit-codes.html),
over all versions together. pytest-uv's own errors are usage errors (exit code 4):

- no Python version matches (`auto` with no suitable interpreter);
- `declared` without `[tool.pytest-uv] versions`, or `auto` without `requires-python`;
- uv failed to build an environment (the message includes uv's error output);
- `-n` or a conflicting `--dist`.

## Related pytest options

| Option         | With pytest-uv                                                                                             |
| -------------- | ---------------------------------------------------------------------------------------------------------- |
| `-v`           | Also streams uv's output while environments are built                                                      |
| `--lf`, `--ff` | Work, but re-run failures on every version ([details](../guide/debugging.md#re-run-last-failures-with-lf)) |
| `-x`           | Stops the whole session at the first failure on any version                                                |
| `-s`           | Has no effect on workers (an xdist limitation)                                                             |
| `-p no:uv`     | Disables the plugin                                                                                        |
