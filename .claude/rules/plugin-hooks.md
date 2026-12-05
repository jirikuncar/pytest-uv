---
paths:
  - "src/pytest_uv/plugin.py"
  - "tests/test_plugin.py"
---

# Plugin hooks and xdist

pytest-uv drives xdist through options, not its internals. Read the xdist source for
the installed version (`.venv/lib/python*/site-packages/xdist/`) before changing how
the two interact; don't rely on memory.

- Hook order: xdist's `pytest_cmdline_main` runs before any `pytest_configure`, and its
  `pytest_configure` is `trylast`. Ours is `tryfirst` and sets `config.option.tx` and
  `config.option.dist = "each"` before xdist reads them.
- `-n`/`--numprocesses` and a `--dist` other than `each` raise `pytest.UsageError`
  together with `--python-versions`. Check both the command line and `addopts`; the
  message names the option and what to do instead.
- The first statement of `pytest_configure` is the worker guard
  (`hasattr(config, "workerinput")`). Every hook that should run on the controller only
  needs the same guard.
- Worker data travels through `workerinput` (set in `pytest_configure_node`), which
  must stay JSON-serialisable (execnet): strings, numbers, lists, dicts.
- A worker replaces the `sys.path` xdist sent with its venv's recorded `sys_path`. Any
  change here needs the integration test that imports a third-party module on each
  worker and checks it resolves under that worker's `sys.prefix`.
- The `python_version` fixture returns `"3.13"` on a pytest-uv worker and `None`
  otherwise; the report header lists the versions on the controller only.
- `--pdb` stays incompatible: xdist rejects it in distribution mode. Point users at
  running the venv's interpreter directly (`skills/pytest-uv-debug`).
