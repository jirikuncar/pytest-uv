# Review instructions

For human reviewers, the Claude review workflow (`.github/workflows/claude-review.yml`)
and the [`review` skill](.claude/skills/review/SKILL.md). The invariants referred to
below are listed in [AGENTS.md](AGENTS.md#invariants).

## What Important means here

Reserve Important for findings that break behaviour users rely on:

- A test runs in the wrong environment: a worker imports from the controller's
  site-packages, or runs on a different Python than its venv.
- A test is skipped on a version silently: fewer results than tests times versions,
  or a worker that collects 0 items without an error.
- The project's `.venv` is modified (plain `uv sync`, `VIRTUAL_ENV`, `--active`).
- A run hangs instead of failing: a subprocess without captured output and an error
  path, a lock never released, a worker doing controller work (missing worker guard).
- A uv failure that surfaces as a traceback or is swallowed, instead of a
  `pytest.UsageError` with uv's stderr.
- A stale venv reused: something that changes the installed packages but is not in the
  fingerprint, or a stamp written before the install finished.
- `-n`, `--numprocesses` or `--dist` accepted silently with `--python-versions`.
- Paths resolved from the working directory instead of `config.rootpath`.
- `pytest_configure` no longer `tryfirst`, or xdist internals used where an option
  would do.
- A guard weakened: a test skipped, xfailed or deleted to get green, a timeout raised
  without a reason.
- Secrets, `.pytest-uv/`, `.venv/` or `dist/` committed.

Other style and naming points are Nit at most.

## Always check

- A bug fix has a test that fails without it; a feature has a test that specifies it.
- Unit tests mock `subprocess` and assert on argv and `env`; anything that runs uv is
  marked `integration` and runs under a timeout.
- uv flags exist in the uv version CI installs (`--only-installed`, not `--installed`).
- User-visible changes (options, config keys, defaults, error messages) are documented
  in `docs/` and in the matching `skills/*/SKILL.md`; `context7.json` rules still hold.
- Plugin manifests share one `version` and pass `claude plugin validate --strict .`.
- Workflows pin third-party actions by full commit SHA and grant least privilege.

## Correctness questions

- With and without `uv.lock`? With a `test` group, a `dev` group, neither?
- Run from a subdirectory of the rootdir? With `venv-dir` absolute and relative?
- Two pytest runs at once on the same tree? A venv left half-built by a killed run?
- A version uv must download? One that isn't available at all?
- `auto` with a pre-release or free-threaded interpreter installed?
- macOS and Linux paths (`bin/python`), and Windows (`Scripts/python.exe`) where
  supported?

## Do not report

- What CI enforces: ruff lint and format, mdformat, YAML/TOML checks.
- `uv.lock` changes, unless they contradict the change.
- Speculation you didn't try to reproduce. Run it, or mark it Unverified.

## Cap the nits

At most five Nits per review; count the rest in the summary. After the first review
of a pull request, report Important findings only.
