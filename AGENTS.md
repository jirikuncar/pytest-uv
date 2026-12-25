# AGENTS.md

Guide for contributors and coding agents working on pytest-uv. Claude Code reads it
through [.claude/CLAUDE.md](.claude/CLAUDE.md); review rules are in [REVIEW.md](REVIEW.md).

pytest-uv is a pytest plugin: `pytest --python-versions 3.12,3.13` prepares one venv
per version with `uv` and runs the whole suite once per version on pytest-xdist
workers. The code is in `src/pytest_uv/`: `plugin.py` (pytest hooks), `resolver.py`
(which versions), `envs.py` (building the venvs) and `scheduler.py` (which worker runs
what). User documentation is in
`docs/`; the Agent Skills shipped to users are in `skills/`.

## Commands

```bash
uv sync                                                   # dev environment
uv run pytest -m "not integration"                        # unit tests, under a second
uv run pytest tests/test_resolver.py -k auto              # one file or test
timeout 60 uv run pytest tests/test_smoke_multiversion.py --python-versions=3.12,3.13 -v
timeout 300 uv run pytest -m integration -v               # end to end
uv run pre-commit run --files <changed files>             # lint and format what you touched
```

Install the interpreters the integration tests use first: `uv python install 3.12 3.13`.

`action.yml` (with `action/versions.py`) is the GitHub Action users run as
`uses: jirikuncar/pytest-uv@<tag>`. CI dogfoods it: the `unit` job runs
`uv run pytest -m "not integration" --python-versions <3.11..3.15>` through `uses: ./`.
Reproduce that locally with
`uv run pytest -m "not integration" --python-versions 3.11,3.12,3.13,3.14,3.15`.

## How to work

- Run only the tests your change affects; CI runs the rest. Run the smoke test before
  pushing a change to `src/`.
- Format and lint only the files you modified (`pre-commit run --files ...`), not the
  whole tree.
- Wrap every command that starts `uv` subprocesses (integration tests, venv creation,
  installs) in `timeout`. Unit tests don't need it.
- A bug fix starts with a test that fails without it. Mock `subprocess` in unit tests;
  real `uv` calls belong in `integration` tests.
- Keep changes surgical: no unrelated refactors, no new options nobody asked for.
- No comments that restate the code. Docstrings say what a public function is for.
- Behaviour visible to users is documented in `docs/` and, when it changes a command
  or default, in the matching `skills/*/SKILL.md`.

## Git

- Never force push, `--force-with-lease` included. Resolve a rejected push by merging.
- Agents don't open pull requests unless asked.
- Commit messages: imperative subject, a body that says why. Agents add a
  `Co-Authored-By:` trailer naming the agent.
- Never commit `.pytest-uv/`, `.venv/`, `dist/` or secrets.

## Invariants

Each of these was a real bug. Breaking one causes hangs or tests running in the wrong
environment, usually without a clear error.

1. **`pytest_configure` is `tryfirst=True`.** xdist's own `pytest_configure` (trylast)
   decides whether to distribute from `config.option.tx` and `dist`; ours must set them
   first.
1. **Worker guard.** The plugin is installed in every worker venv, so its hooks run on
   workers too. `if hasattr(config, "workerinput"): return` comes first in
   `pytest_configure`; without it each worker tries to build venvs.
1. **`--dist each`, one worker per environment unless `-n`.** `--python-versions` with
   `--tx`, `--pdb` or a `--dist` other than `each` is a `pytest.UsageError`, not a
   silent rewrite. With `-n N`, `scheduler.py` shares N workers between the environments;
   a test runs once per environment.
1. **Workers never erase coverage data.** Workers start while others have finished, and
   pytest-cov erases `.coverage.*` as it loads, so workers get `cov_append`.
1. **Workers import from their own venv.** xdist sends the controller's `sys.path` to
   every `popen` worker (`xdist/remote.py`: `sys.path = change_sys_path`). In
   `pytest_configure_node`, pytest-uv rewrites that list (`xdist.workermanage._sys_path`)
   to the controller's script directory and `PYTHONPATH` entries followed by the
   `sys_path` recorded for that venv, and restores it in `pytest_unconfigure`. A worker
   never imports the controller's site-packages. Test: third-party modules on a worker resolve under
   that worker's `sys.prefix`, and the project's own package imports.
1. **Never touch the project `.venv`.** With `uv.lock`, a venv is built with
   `uv venv --clear` then `UV_PROJECT_ENVIRONMENT=<venv> uv sync --frozen --python <ver>`;
   plain `uv sync`
   without `UV_PROJECT_ENVIRONMENT` targets `.venv` and replaces the controller's
   environment. Without a lockfile, use `uv venv --clear` and
   `uv pip install --python <venv python>`. Never select a venv through `VIRTUAL_ENV`.
1. **Rebuilding never fails on leftovers.** `uv venv --clear`; a per-venv file lock
   (`<venv-dir>/.py<version>.lock`) keeps two pytest runs from building the same venv.
   The stamp is written only after the venv is complete.
1. **The stamp covers every input.** `.pytest-uv-stamp` (JSON: `fingerprint`,
   `version`, `python` full version, `sys_path`) is reused only when the fingerprint
   matches. Anything that
   changes what gets installed (a file, the version, `sync-args`, `install-args`) must
   be part of the fingerprint.
1. **uv failures are usage errors.** uv's output is captured; a failure raises
   `pytest.UsageError` (`pytest-uv: command failed with exit code N: ...`) with uv's
   output. `-v` streams it, prefixed `[py3.13]`.
1. **Paths resolve from `config.rootpath`**, never the working directory:
   `pyproject.toml`, `uv.lock` and `venv-dir`.
1. **`uv python list --only-installed --output-format json`.** `--installed` does not
   exist. `auto` keeps CPython final releases only.

## Timeouts

| Command                  | Timeout | Expected |
| ------------------------ | ------- | -------- |
| Unit tests               | 10s     | under 1s |
| Smoke test, cached venvs | 30s     | 1-2s     |
| Smoke test, fresh venvs  | 60s     | 10-15s   |
| Integration tests        | 300s    | 30-90s   |
| A single `uv` command    | 30s     | 1-5s     |

If a command takes three times longer than expected, stop and investigate:

1. `uv --version`: an old uv lacks flags pytest-uv uses.
1. `rm -rf .pytest-uv/` (or the `venv-dir` of a fixture project): stale venvs.
1. `uv python list --only-installed`: is the version there?
1. `timeout 10 uv venv --python 3.12 /tmp/check-venv`: if this hangs, uv or the network is
   the problem, not the plugin.
1. Run pytest with `-v` to stream uv's output and see which step hangs.

Workers that collect 0 items mean the test files are outside the rootdir or a
`conftest.py` filters them (`collect_ignore_glob` excludes `tests/fixtures/*`).

## Testing gotchas

- `MagicMock()` invents any attribute, so `hasattr(mock, "workerinput")` is `True`. Use
  the controller-config helper in `tests/test_plugin.py`, which deletes `workerinput`,
  before calling `pytest_configure`.
- `collect_ignore_glob` lives in `tests/conftest.py`; pytest doesn't read it from
  `pyproject.toml`.
- `tests/fixtures/sample_project/` is a real project the integration tests run pytest-uv
  on. Copy it to `tmp_path` before running so tests don't share venvs or stamps.
- `integration` tests are skipped when `uv` isn't on `PATH`.
- No test may depend on another having run, on the working directory or on
  environment variables another test sets; use `tmp_path` and `monkeypatch`.

## Topic rules

Claude Code loads these when it reads a matching file; other agents read the one that
fits before editing there.

| Rule                                            | When                                              |
| ----------------------------------------------- | ------------------------------------------------- |
| [plugin-hooks](.claude/rules/plugin-hooks.md)   | `src/pytest_uv/plugin.py`, xdist integration      |
| [envs](.claude/rules/envs.md)                   | `src/pytest_uv/envs.py`, anything that calls `uv` |
| [writing-tests](.claude/rules/writing-tests.md) | `tests/`                                          |
| [agent-skills](.claude/rules/agent-skills.md)   | `skills/`, plugin manifests, `context7.json`      |

`skills/` ships to users through the plugin manifests; `.claude/skills/` holds
maintainer workflows (`review`, `release`, `ship`) and is not shipped. Keep this file
and each rule under 200 lines.
