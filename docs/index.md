---
description: "pytest-uv runs your whole pytest suite on several Python versions in one command, with per-version environments built by uv and one pytest-xdist worker per version."
---

# pytest-uv

Run your test suite on every Python version you support, in one `pytest` command.

```bash
uv add --dev pytest-uv
uv run pytest --python-versions 3.11,3.12,3.13,3.14
```

pytest-uv builds a virtual environment for each version with
[uv](https://docs.astral.sh/uv/), starts one
[pytest-xdist](https://pytest-xdist.readthedocs.io/) worker in each, and runs every
test once per version. The failures of all versions come back in one report, so a
test that breaks only on 3.11 shows up before you push, not in the third job of a CI
matrix.

```text
$ uv run pytest --python-versions 3.11,3.12,3.13
created: 3/3 workers
3 workers [4 items]
............                                                             [100%]
============================== 12 passed in 2.01s ==============================
```

Four tests, three versions, twelve results.

## How it works

1. **Resolve versions.** From the list you pass, from `[tool.pytest-uv] versions`
   (`declared`), or from the installed interpreters that satisfy `requires-python`
   (`auto`). See [Choosing versions](guide/versions.md).
1. **Prepare environments.** For each version, `.pytest-uv/py<version>` is synced from
   `uv.lock` (`uv sync --frozen`), or installed with `uv pip install` when there is no
   lock file. Environments are built in parallel and reused until `pyproject.toml`,
   `uv.lock` or the settings change. See [Environments](guide/environments.md).
1. **Run.** One xdist worker per version, each importing only from its own
   environment, with `--dist each`. See [Worker isolation](guide/isolation.md).

## Where to go next

| If you want to                 | Read                                                                          |
| ------------------------------ | ----------------------------------------------------------------------------- |
| Try it on a project            | [Quickstart](quickstart.md)                                                   |
| Know whether it fits           | [Why pytest-uv?](motivation.md) and [Comparisons](alternatives/index.md)      |
| Run it in CI                   | [GitHub Actions](recipes/ci.md)                                               |
| Debug a failure on one version | [Debugging failures](guide/debugging.md)                                      |
| Measure coverage               | [Coverage](guide/coverage.md)                                                 |
| Test with and without extras   | [Extras](guide/extras.md)                                                     |
| Test several Django versions   | [Dependency versions](guide/dependencies.md)                                  |
| Look up an option or setting   | [Command line](reference/cli.md), [Configuration](reference/configuration.md) |
| Let a coding agent use it      | [Coding agents](recipes/agents.md)                                            |
