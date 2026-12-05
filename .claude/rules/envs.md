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

- Project `.venv` is off limits. Lockfile path:
  `UV_PROJECT_ENVIRONMENT=<venv> uv sync --frozen --python <ver> <sync-args>`, with the
  variable passed in `env=` of that subprocess only, never `os.environ`. No lockfile:
  `uv venv --clear --python <ver> <venv>`, then `uv pip install --python <venv python> <install-args>`.
- pytest and pytest-xdist are installed only when the venv lacks them, so a project's
  own pinned versions win.
- All paths come from `config.rootpath`: `pyproject.toml`, `uv.lock`, `venv-dir`.
- Capture uv's stdout and stderr. On a non-zero exit raise `pytest.UsageError` with the
  command and uv's stderr; with `-v`, stream the output instead of capturing it.
- Stamp file `.pytest-uv-stamp` in each venv: JSON with `fingerprint`, the full Python
  version and `sys_path`. Add any new input that changes the installed packages to the
  fingerprint, with a test that the venv rebuilds when it changes.
- Versions are prepared in parallel; each venv takes a file lock before it is checked
  or built, so two pytest runs on the same tree don't race.
- Resolver `auto`: `uv python list --only-installed --output-format json`, CPython
  final releases only (no free-threaded, no pre-release), filtered by `requires-python`.
- Unit tests mock `subprocess.run` and assert on the exact argv and `env`; real uv
  calls go in `integration` tests under `timeout`.
