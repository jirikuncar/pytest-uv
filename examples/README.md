# Examples

Each directory is a small project you can run from a checkout of this repository.
They install pytest-uv from the checkout (`[tool.uv.sources]` points at `../..`),
so they test the code next to them; in your own project, add it from PyPI instead.

| Example                                    | Shows                                                                                      |
| ------------------------------------------ | ------------------------------------------------------------------------------------------ |
| [`minimal/`](minimal/)                     | A uv project with `uv.lock`: `uv sync`, then `pytest --python-versions`                    |
| [`dependency-groups/`](dependency-groups/) | Which dependency groups go into the per-version environments (`sync-args`, `install-args`) |
| [`github-actions/`](github-actions/)       | A GitHub Actions workflow running `pytest --python-versions auto`                          |

Documentation: <https://jirikuncar.github.io/pytest-uv/>
