# GitHub Actions

[`.github/workflows/tests.yml`](.github/workflows/tests.yml) runs the whole test suite
on every Python version your project supports, in one job:

1. `astral-sh/setup-uv` installs uv.
1. `uv python install 3.11 3.12 3.13 3.14` installs the interpreters.
1. `uv sync --locked` installs the project, with pytest-uv in its `dev` group.
1. `uv run pytest --python-versions auto` tests each installed version that
   `requires-python` allows.

The [pytest-uv action](https://jirikuncar.github.io/pytest-uv/recipes/ci/) wraps these
steps in one `uses: jirikuncar/pytest-uv@<tag>` step; this file shows them spelled out.

Copy the file to `.github/workflows/` in your project and edit the version list.
`auto` also picks interpreters that are already on the runner (Ubuntu 24.04 ships
Python 3.12); to test an exact list, use `--python-versions 3.11,3.12,3.13,3.14`
or `--python-versions declared` with `[tool.pytest-uv] versions`.

You need neither `actions/setup-python` nor the `python-version` input of `setup-uv`
(which selects a single version): `uv python install` provides the interpreters.

Compared with a matrix of one job per version, this runs one checkout and one `uv sync`,
and reports every version in one pytest summary. A matrix still fits when versions need
different operating systems or system packages.
