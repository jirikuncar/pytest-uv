# Contributing to pytest-uv

Bug reports, feature requests, docs fixes and code are all welcome.

## Before you start

- Search [existing issues](https://github.com/jirikuncar/pytest-uv/issues) first.
- Open an issue before a large change, so the design can be agreed on before
  you write code.
- Report security vulnerabilities privately, see [SECURITY.md](SECURITY.md).

## Development

Architecture, invariants and troubleshooting: [AGENTS.md](AGENTS.md).
`make help` lists every target.

```bash
make sync              # uv sync
make hooks-install     # pre-commit git hook
make test              # unit tests
make test-integration  # needs: uv python install 3.12 3.13
make lint              # every pre-commit hook on all files
make build             # sdist and wheel, checked with twine
```

## Pull requests

1. Fork the repository and create a branch from `main`.
1. Add tests: unit tests for logic, an integration test (`@pytest.mark.integration`)
   for anything that creates environments or runs workers.
1. Run `make lint` and `make test`, and `make test-integration` if you changed `src/`.
1. Keep the pull request focused on one change and describe what changed and why.
   Reference the issue it resolves (`Fixes #123`).
1. Fill in the pull request template, including the AI disclosure.

CI must pass before merge.

## AI-assisted contributions

pytest-uv is developed with AI coding agents, and contributions made with them are
welcome under these rules:

- **Disclose it.** State in the pull request description which tool was used and
  for what. Add a `Co-Authored-By:` trailer to commits written with an agent.
- **You are the author.** You must understand, run and be able to explain every
  line you submit.
- **No unreviewed output.** Pull requests and issues that are visibly unedited agent
  output may be closed without review.
- **Verify claims.** Behavior claims in descriptions and docs must be backed by
  tests or references.

## Releases

The version comes from the git tag (hatch-vcs). To release, push a tag `vX.Y.Z` on
`main`:

```bash
git tag -a vX.Y.Z -m vX.Y.Z
git push origin vX.Y.Z
```

The [Release workflow](.github/workflows/release.yml) runs CI, builds and checks the
sdist and wheel, verifies the tag matches the built version, publishes to PyPI with
trusted publishing and creates a GitHub release with generated notes. Label pull
requests (`breaking`, `enhancement`, `bug`, `documentation`, `dependencies`) so the
notes are grouped ([.github/release.yml](.github/release.yml)).

Supporting a new CPython means adding it to the classifiers in `pyproject.toml` and
the unit test matrix in `.github/workflows/ci.yml`.

## License

Contributions are licensed under the [MIT License](LICENSE).
