# CLAUDE.md

Read [AGENTS.md](AGENTS.md) for the full development guide, critical invariants, and troubleshooting. This file provides the quick-reference essentials.

## Quick Start

```bash
uv sync                     # install dependencies
uv run pytest tests/test_plugin.py tests/test_envs.py tests/test_resolver.py -v  # unit tests (~0.25s)
timeout 60 uv run pytest tests/test_smoke_multiversion.py --python-versions=3.12,3.13 -v  # integration (~2s cached)
```

## Rules

- **Never force push.** Always use `git push` without `--force` or `--force-with-lease`.
- **Always use `timeout`** when running integration tests or any command that calls `uv` subprocess (venv creation, pip install). Unit tests don't need timeout.
- **Run `uv run pre-commit run --all-files` before committing.** Fix any failures before creating the commit. Pre-commit runs ruff (lint + format), whitespace/YAML/TOML checks, merge-conflict detection, and markdown formatting.
- **Run unit tests before committing.** Run the smoke test before pushing if you changed source files.
- **Keep architecture docs up to date.** When changing any source file under `src/` or `tests/`, update the Architecture and File Layout sections in [AGENTS.md](AGENTS.md) to reflect the current state of the code.

## Timeouts — Expected Durations

| What                | Timeout | Expected |
| ------------------- | ------- | -------- |
| Unit tests          | 10s     | 0.25s    |
| Smoke (cached)      | 30s     | 1-2s     |
| Smoke (fresh venvs) | 60s     | 10-15s   |
| Full e2e            | 120s    | 30-60s   |

If any command exceeds its expected duration by 3x, stop and investigate — don't wait for the full timeout. See "If tests hang or time out" in AGENTS.md.

## Key Invariants (see AGENTS.md for details)

1. Use `uv pip install --python <bin>` — never `uv sync` — for per-version venvs
1. `pytest_configure` must be `tryfirst=True` (not `trylast`)
1. Set `config.option.numprocesses = 0` after building tx specs
1. Worker guard: `if hasattr(config, "workerinput"): return`
1. `uv python list --only-installed` (not `--installed`)
1. Test mocks: delete `workerinput` from MagicMock before testing `pytest_configure`
