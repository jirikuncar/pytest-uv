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
- With `--python-versions`, `--tx`, `--pdb`, a `--dist` other than `each`, and a
  disabled xdist raise `pytest.UsageError`. `-n N` means N // environments workers per
  environment: a wrapper on `pytest_cmdline_main` sets `dist=each` before xdist turns
  `-n` into `load`, each worker's spec carries `//shard=<i>` (it survives xdist's
  replacement of a crashed worker, a gateway id does not), and the workers' trailing
  `pytest_collection_modifyitems` keeps every n-th item. The
  message starts with `pytest-uv:`, names the option and says what to do instead.
- `--collect-only` resolves versions but builds no venvs.
- The first statement of `pytest_configure` is the worker guard
  (`hasattr(config, "workerinput")`). Every hook that should run on the controller only
  needs the same guard.
- Worker data travels through `workerinput` (set in `pytest_configure_node`), which
  must stay JSON-serialisable (execnet): strings, numbers, lists, dicts.
- Worker isolation rewrites `xdist.workermanage._sys_path` in place per node in
  `pytest_configure_node` (controller script dir and `PYTHONPATH` entries, then the
  venv's recorded `sys_path`) and restores it in `pytest_unconfigure`. It relies on a
  private xdist name: a new xdist release must be checked against it. Any change here
  needs the integration test that imports a third-party module on each worker and
  checks it resolves under that worker's `sys.prefix`.
- The `python_version` fixture returns `"3.13"` on a pytest-uv worker and `None`
  otherwise; the report header lists the versions on the controller only.
- `--pdb` stays incompatible: xdist rejects it in distribution mode. Point users at
  running the venv's interpreter directly (`skills/pytest-uv-debug`).
