---
description: "Test every Python version against several versions of a dependency, such as Django 4.2 and 5.2, with pytest-uv --deps, and write tests that depend on the pinned version."
---

# Dependency versions

A library that supports several versions of a dependency should be tested against
each. `--deps` multiplies the version matrix by the versions of a package: each
combination gets its own environment and worker, and every test runs on each.

```bash
uv run pytest --python-versions 3.12,3.13 --deps django=4.2,5.1,5.2
```

That is six workers: `3.12~django-4.2`, `3.12~django-5.1` and so on, living in
`.pytest-uv/py3.12~django-4.2`. A version such as `4.2` means `==4.2.*`; anything
else must be one specifier clause such as `>=5`, `<5` or `~=4.2`, which installs the
newest match.

Values are parsed with `packaging` as PEP 440 versions or specifiers, and only those two
forms are accepted. The comma always separates versions, so ranges are not
possible (`>=4.2,<5` is the two cells `>=4.2` and `<5`); use `~=4.2` or pin each
version. `4.2.*` is written `4.2`.

Repeat the option to multiply packages, and combine it with [extras](extras.md):

```bash
uv run pytest --python-versions 3.12,3.13 \
  --deps django=4.2,5.2 --deps pydantic=2.5,2.11 --extras=-,postgres
```

To keep the versions in `pyproject.toml`:

```toml
[tool.pytest-uv.deps]
django = ["4.2", "5.1", "5.2"]
pydantic = ["2.5", ">=2.11"]
```

```bash
uv run pytest --python-versions declared --deps declared
```

## How versions are installed

The project installs as usual first. With `uv.lock`, each environment is synced and the
pinned versions are installed over it, then `uv pip check` verifies the result. Without
a lockfile, the pins join the install, so uv resolves them together with the project.

Either way, a pin that the project's own requirements rule out stops the run with uv's
message instead of testing something else: widen the project's range, or drop that cell.
Changing a pin rebuilds only its environment.

## Tests that depend on the version

The `python_deps` fixture holds the pins of the current worker, such as
`{"django": "4.2"}`, `{}` without `--deps`, or `None` without `--python-versions`:

```python
import django
import pytest


def test_new_api(python_deps):
    if python_deps and python_deps.get("django") == "4.2":
        pytest.skip("needs Django 5")
    ...
```

For checks on the installed version itself, prefer `django.VERSION` or
`importlib.metadata.version("django")`, which also work outside pytest-uv.
