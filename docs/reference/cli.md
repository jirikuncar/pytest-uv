---
description: "Reference for the pytest-uv command-line options --python-versions, --extras and --deps: their values, how they set up pytest-xdist, and the options they cannot be combined with."
---

# Command line

pytest-uv adds two options to pytest. They appear under `Multi-version testing with uv`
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

## `--extras`

```text
--extras=SETS
```

Runs every version once per set of the project's extras, each in its own environment
(`<venv-dir>/py3.13+postgres`) and worker. Requires `--python-versions`.

| Value                       | Meaning                                                                |
| --------------------------- | ---------------------------------------------------------------------- |
| `-,postgres,postgres+redis` | Comma-separated sets; `+` joins extras within a set, `-` is no extras. |
| `declared`                  | The sets in [`[tool.pytest-uv] extras`](configuration.md#extras).      |

Without the option, each version is tested once without extras. See
[Extras](../guide/extras.md).

## `--deps`

```text
--deps=PACKAGE=VERSIONS
```

Runs every version once per version of a dependency, each in its own environment
(`<venv-dir>/py3.13~django-4.2`) and worker. Requires `--python-versions`.

| Value             | Meaning                                                                                        |
| ----------------- | ---------------------------------------------------------------------------------------------- |
| `django=4.2,5.2`  | A version means `==4.2.*`; a single specifier clause, such as `>=5` or `~=4.2`, is used as is. |
| repeated `--deps` | Packages multiply: `--deps django=4.2,5.2 --deps pydantic=2.5,2.11` is four cells.             |
| `declared`        | The versions in [`[tool.pytest-uv.deps]`](configuration.md#deps).                              |

Without the option, dependencies resolve as the project says. See
[Dependency versions](../guide/dependencies.md).

## What it sets for pytest-xdist

With `--python-versions`, pytest-uv configures xdist itself:

| xdist option           | Value                                                                 |
| ---------------------- | --------------------------------------------------------------------- |
| `--tx`                 | One `popen//python=<venv-dir>/py<version>/bin/python` per environment |
| `--dist`               | `each`: every test runs on every worker, so once per environment      |
| `--max-worker-restart` | Four per environment, unless set                                      |

## Options it cannot be combined with

Each of these, together with `--python-versions`, stops pytest with a usage error
(exit code 4) that says why:

| Option                     | Why                                                                                                                                                                                    |
| -------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `-n`, `--numprocesses`     | Each version gets exactly one worker. To spread one version's tests over CPUs, run `pytest -n auto` without `--python-versions`. `-n 0` is accepted, to cancel an `-n` from `addopts`. |
| `--dist` other than `each` | `load`, `loadscope` and the other modes split tests between workers, so each test would run on one version only.                                                                       |
| `--tx`                     | pytest-uv creates one worker per version itself.                                                                                                                                       |
| `--pdb`                    | Debuggers need a terminal, which xdist workers don't have; see [Debugging failures](../guide/debugging.md#step-through-with-pdb-or-breakpoint).                                        |
| `-p no:xdist`              | The workers are xdist workers.                                                                                                                                                         |

## Exit codes

pytest's usual [exit codes](https://docs.pytest.org/en/stable/reference/exit-codes.html),
over all versions together. pytest-uv's own errors are usage errors (exit code 4),
with messages starting `pytest-uv:`:

- no Python version matches (`auto` with no suitable interpreter);
- `declared` without `[tool.pytest-uv] versions`, or `auto` without `requires-python`;
- a version that is not a valid version request;
- `--deps` without `--python-versions`, a malformed value, a package listed twice, or
  versions that conflict with the project's requirements;
- `--extras` without `--python-versions`, an extra that `[project.optional-dependencies]`
  does not define, or `--extras` with custom `install-args` and no `uv.lock`;
- an invalid `[tool.pytest-uv]` value (for example `sync-args` that is not a list of strings);
- `uv` not found on `PATH` (or in the `UV` environment variable);
- uv failed to build an environment (the message includes uv's output);
- one of the options above.

With `--collect-only`, versions are resolved but no environments are built.

## Related pytest options

| Option         | With pytest-uv                                                                                             |
| -------------- | ---------------------------------------------------------------------------------------------------------- |
| `-v`           | Also streams uv's output while environments are built                                                      |
| `--lf`, `--ff` | Work, but re-run failures on every version ([details](../guide/debugging.md#re-run-last-failures-with-lf)) |
| `-x`           | Stops the whole session at the first failure on any version                                                |
| `-s`           | Has no effect on workers (an xdist limitation)                                                             |
| `-p no:uv`     | Disables the plugin                                                                                        |
