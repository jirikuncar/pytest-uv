---
description: "How to write tests that behave differently per Python version under pytest-uv: sys.version_info markers, the python_version fixture, and the report header."
---

# Version-specific tests

Every test runs on every version. Some tests only make sense on some of them, and
some failures are expected on one of them.

## Skip or expect a failure with `sys.version_info`

The usual pytest markers work, because each worker evaluates them in its own
interpreter:

```python
import sys

import pytest


@pytest.mark.skipif(sys.version_info < (3, 13), reason="batched(strict=True) is 3.13+")
def test_batched_strict():
    from itertools import batched

    with pytest.raises(ValueError):
        list(batched("abc", 2, strict=True))


@pytest.mark.xfail(sys.version_info >= (3, 14), reason="upstream bug, see #123", strict=True)
def test_known_regression():
    ...
```

## The `python_version` fixture

`python_version` is the minor version the current worker runs, as a string such as
`"3.13"`, or `None` when pytest runs without `--python-versions`:

```python
def test_cache_file_name(tmp_path, python_version):
    suffix = python_version or "local"
    path = tmp_path / f"cache-{suffix}.json"
    path.write_text("{}")
    assert path.exists()
```

Use it to name per-version output files (coverage data, snapshots, logs) so workers
don't overwrite each other, or to include the version in a message. To decide what
the code under test should do, prefer `sys.version_info`: it also works without
pytest-uv.

## The report header

With `--python-versions`, pytest's header lists the versions being tested, next to
the `platform` line of the controller. The controller's own Python (`platform linux -- Python 3.13.x`) is the one pytest-uv runs in, not one of the tested versions.

## Failures per version

xdist reports a failure once per worker. With `-v`, xdist first prints each worker's
interpreter, then prefixes every result with the worker id:

```text
[gw0] linux Python 3.11.18 cwd: /home/you/chunks
[gw1] linux Python 3.12.16 cwd: /home/you/chunks
[gw2] linux Python 3.13.18 cwd: /home/you/chunks
...
[gw0] [ 25%] FAILED tests/test_chunks.py::test_even_split
[gw2] [ 50%] PASSED tests/test_chunks.py::test_even_split
```

Workers are created in version order, so `gw0` is the lowest version tested.
