# Changelog

All notable changes to pytest-uv. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/) (before 1.0, a minor release may break).

## [Unreleased]

### Added

- `--extras=-,postgres,postgres+redis` runs every version once per set of extras, each
  in its own environment and worker; `--extras declared` reads `[tool.pytest-uv] extras`. The `python_extras` fixture holds the worker's set, and the Action has an
  `extras` input. See [Extras](https://jirikuncar.github.io/pytest-uv/guide/extras/).

- `--deps django=4.2,5.2` runs every version once per version of a dependency, each in
  its own environment and worker; packages multiply, and `--deps declared` reads
  `[tool.pytest-uv.deps]`. The `python_deps` fixture holds the worker's pins, and the
  Action has a `deps` input. See
  [Dependency versions](https://jirikuncar.github.io/pytest-uv/guide/dependencies/).

- `-n N` with `--python-versions` shares N workers between the environments and moves
  them to the environments with tests left. Before, `-n` was a usage error. See
  [Using more cores](https://jirikuncar.github.io/pytest-uv/guide/versions/#using-more-cores).

### Fixed

- `--cov` (pytest-cov) with `--python-versions` crashed with `'Central' object has no attribute 'configure_node'`. Coverage from every version now combines into one
  report. See [Coverage](https://jirikuncar.github.io/pytest-uv/guide/coverage/).
- A worker that cannot start, such as one missing a plugin, is no longer replaced
  forever: `--max-worker-restart` defaults to four per version, as with `-n`.
- A run no longer fails with "no tests ran" when the last environment to finish
  collecting has no tests.

## [0.1.0] - 2026-12-05

First release. pytest-uv is alpha: options and behaviour may change between releases.

### Added

- `pytest --python-versions` runs the whole suite once per Python version, each on its
  own pytest-xdist worker, with results in one report. Versions come from an explicit
  list (`3.12,3.13`), `[tool.pytest-uv] versions` (`declared`) or every installed
  CPython matching `requires-python` (`auto`).
- One environment per version under `.pytest-uv/`, built with uv: `uv sync --frozen`
  when the project has a `uv.lock`, `uv pip install` otherwise. Versions are prepared
  in parallel, cached until an input changes, and locked against concurrent runs.
- Workers import only from their own environment, never from the controller's.
- `[tool.pytest-uv]` settings: `versions`, `venv-dir`, `sync-args`, `install-args`.
- `python_version` fixture and a report header listing the tested versions.
- Usage errors for options that cannot work with `--python-versions`: `-n`, `--tx`,
  `--pdb` and `--dist` other than `each`.
- GitHub Action: `uses: jirikuncar/pytest-uv@v0.1.0` installs uv and the interpreters,
  syncs the project and runs pytest on every version.
- Agent Skills and plugin manifests for Claude Code, Codex and Cursor, and a docs site
  with `llms.txt` at <https://jirikuncar.github.io/pytest-uv/>.

[0.1.0]: https://github.com/jirikuncar/pytest-uv/releases/tag/v0.1.0
