---
paths:
  - "tests/**"
---

# Writing tests

- Unit tests (no marker) mock subprocesses and run in well under a second in total.
  Anything that runs `uv` or starts workers is `@pytest.mark.integration`.
- Integration tests copy `tests/fixtures/sample_project/` to `tmp_path` and run pytest
  there in a subprocess, under a timeout, with `--python-versions` limited to versions
  CI installs (see `.github/workflows/`).
- To call `pytest_configure` with a mock config, delete `workerinput` from the
  `MagicMock` first, or the worker guard returns early and the test passes vacuously.
- A test must not depend on another having run, on the working directory or on
  environment variables; use `tmp_path` and `monkeypatch`.
- Assert on behaviour users see (argv passed to uv, the `UsageError` message, the tx
  specs, test outcomes per worker), not on private helpers' return values.
- No `time.sleep`, no skipped or xfailed test to get CI green.
