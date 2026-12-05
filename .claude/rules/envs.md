---
paths:
  - "src/pytest_uv/envs.py"
  - "src/pytest_uv/resolver.py"
  - "tests/test_envs.py"
  - "tests/test_resolver.py"
---

# Building venvs and calling uv

Check every uv flag against `uv <command> --help` of the uv version CI uses; uv
renames and removes flags between minor releases.

- Project `.venv` is off limits. Every venv starts with
  `uv venv --clear --python <ver> <venv>`. Lockfile:
  `UV_PROJECT_ENVIRONMENT=<venv> uv sync --frozen --python <ver> <sync-args>`, with the
  variable passed in `env=` of that subprocess only, never `os.environ`, and
  `VIRTUAL_ENV` removed from that env. No lockfile:
  `uv pip install --python <venv python> <install-args>`.
- A probe (`<venv python> -I -c ...`) records the full version, `sys.path` and which of
  pytest, xdist and pytest_uv are missing; only missing ones are installed, so a
  project's own pinned versions win.
- All paths come from `config.rootpath`: `pyproject.toml`, `uv.lock`, `venv-dir`.
- Capture uv's stdout and stderr. On a non-zero exit raise `pytest.UsageError` with the
  command and uv's stderr; with `-v`, stream the output instead of capturing it.
- Stamp file `.pytest-uv-stamp` in each venv: JSON with `fingerprint`, the full Python
  version and `sys_path`. Add any new input that changes the installed packages to the
  fingerprint, with a test that the venv rebuilds when it changes.
- Versions are prepared in parallel (one thread each); each venv takes
  `<venv-dir>/.py<version>.lock` before its stamp is read or the venv built, so two
  pytest runs on the same tree don't race. The stamp is written last.
- Resolver `auto`: `uv python list --only-installed --output-format json`, CPython
  final releases only (no free-threaded, no pre-release), filtered by `requires-python`.
- Unit tests mock `subprocess.run` and assert on the exact argv and `env`; real uv
  calls go in `integration` tests under `timeout`.
