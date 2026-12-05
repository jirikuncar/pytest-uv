# Security Policy

## Supported versions

Only the latest release on PyPI receives security fixes.

## Reporting a vulnerability

Do not open a public issue. Report it privately through
[GitHub private vulnerability reporting](https://github.com/jirikuncar/pytest-uv/security/advisories/new).

Include the affected version, a minimal reproduction and the impact you expect.

pytest-uv runs `uv` and the project's own tests with the privileges of the user who
runs pytest, and installs whatever the project's `pyproject.toml` and `uv.lock`
declare. Running an untrusted project's tests is out of scope; a way to make
pytest-uv run code or write files the project did not ask for is in scope.

You can expect an answer within 7 days, and a fix or a plan within 30 days of a
confirmed report. The advisory is published once the fix is released and credits
the reporter unless you ask otherwise.
