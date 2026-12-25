# pytest-uv

[![PyPI](https://img.shields.io/pypi/v/pytest-uv.svg)](https://pypi.org/project/pytest-uv/)
[![Python versions](https://img.shields.io/pypi/pyversions/pytest-uv.svg)](https://pypi.org/project/pytest-uv/)
[![CI](https://github.com/jirikuncar/pytest-uv/actions/workflows/ci.yml/badge.svg)](https://github.com/jirikuncar/pytest-uv/actions/workflows/ci.yml)
[![Docs](https://github.com/jirikuncar/pytest-uv/actions/workflows/docs.yml/badge.svg)](https://jirikuncar.github.io/pytest-uv/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

> [!WARNING]
> pytest-uv is in early development (alpha). Options, configuration and behaviour may
> change between releases without a deprecation period. Worker isolation relies on a
> private pytest-xdist attribute, tested with xdist 3.0 to 3.8. Please
> [report issues](https://github.com/jirikuncar/pytest-uv/issues).

Run your test suite on every Python version you support, in one `pytest` command.

pytest-uv builds a virtual environment per version with [uv](https://docs.astral.sh/uv/),
starts one [pytest-xdist](https://github.com/pytest-dev/pytest-xdist) worker in each, and
runs every test once per version. Failures from all versions come back in one report,
so a test that breaks only on 3.11 shows up before you push.

**Documentation: [jirikuncar.github.io/pytest-uv](https://jirikuncar.github.io/pytest-uv/)**

```bash
uv add --dev pytest-uv
uv run pytest --python-versions 3.11,3.12,3.13
```

```text
created: 3/3 workers
3 workers [4 items]
............                                                             [100%]
============================== 12 passed in 2.01s ==============================
```

**Fits if** your project has a `pyproject.toml`, uv is on `PATH`, and the matrix you
care about is Python versions. Needs Python 3.11+.

|              |                                                                                                                                                                                |
| ------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Versions     | An explicit list, `declared` (`[tool.pytest-uv] versions`), or `auto` (installed interpreters allowed by `requires-python`)                                                    |
| Environments | `.pytest-uv/py<version>`, synced from `uv.lock` with `uv sync --frozen`, or installed with `uv pip install` without a lock file; built in parallel, reused until inputs change |
| Isolation    | Each worker imports only from its own environment; your `.venv` is untouched                                                                                                   |
| In tests     | `sys.version_info` markers as usual, plus a `python_version` fixture (`"3.13"`)                                                                                                |
| Not for      | Running linters or docs per version, dependency-version matrices (use tox or nox), or one version over many CPUs (use `pytest -n auto`)                                        |

## Usage

```bash
pytest --python-versions 3.12,3.13   # these versions; uv downloads missing ones
pytest --python-versions declared    # [tool.pytest-uv] versions
pytest --python-versions auto        # installed CPython matching requires-python
pytest --python-versions 3.13 --lf   # re-run last failures on one version
```

```toml
[tool.pytest-uv]
versions = ["3.11", "3.12", "3.13", "3.14"]
venv-dir = ".pytest-uv"                                  # ignored by git automatically
sync-args = ["--no-default-groups", "--group", "test"]   # with uv.lock
install-args = ["-e", ".", "--group", "test"]            # without uv.lock
```

Each version gets one worker; `-n 16` shares 16 workers between the versions and
moves them to where tests are left. `--pdb` cannot be combined with `--python-versions`
because workers have no terminal. To debug interactively, run the version's
interpreter directly:
`.pytest-uv/py3.13/bin/python -m pytest tests/test_foo.py::test_bar --pdb`.

In GitHub Actions, one step runs the suite on every supported version:

```yaml
- uses: jirikuncar/pytest-uv@v0.1.0
  with:
    python-versions: auto
```

More in the docs: [Quickstart](https://jirikuncar.github.io/pytest-uv/quickstart/),
[GitHub Actions](https://jirikuncar.github.io/pytest-uv/recipes/ci/),
[Debugging failures](https://jirikuncar.github.io/pytest-uv/guide/debugging/),
[Configuration](https://jirikuncar.github.io/pytest-uv/reference/configuration/),
[Comparisons with tox, nox and xdist](https://jirikuncar.github.io/pytest-uv/alternatives/).
Runnable projects are in [`examples/`](https://github.com/jirikuncar/pytest-uv/tree/main/examples).

## Coding agents

In Claude Code:

```text
/plugin marketplace add jirikuncar/pytest-uv
/plugin install pytest-uv@pytest-uv
```

Other agents: [Coding agents](https://jirikuncar.github.io/pytest-uv/recipes/agents/).
The docs are also available as [`llms.txt`](https://jirikuncar.github.io/pytest-uv/llms.txt)
and [`llms-full.txt`](https://jirikuncar.github.io/pytest-uv/llms-full.txt).

## Development

```bash
git clone https://github.com/jirikuncar/pytest-uv
cd pytest-uv
uv sync
uv run pytest tests/test_plugin.py tests/test_envs.py tests/test_resolver.py
```

See [AGENTS.md](https://github.com/jirikuncar/pytest-uv/blob/main/AGENTS.md) for the architecture and the integration tests.

## License

MIT
