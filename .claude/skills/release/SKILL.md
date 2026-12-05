---
name: release
description: Prepare the next pytest-uv release - pick the version, bump the plugin manifests, draft release notes from the commits since the last tag. Never tags or publishes.
disable-model-invocation: true
---

# Prepare a release

The package version comes from the git tag (hatch-vcs). Pushing a `v*` tag runs
`.github/workflows/release.yml`, which tests, builds, publishes to PyPI through trusted
publishing and creates the GitHub release.

1. Last tag and what changed since:
   ```bash
   git fetch --tags origin
   last=$(git describe --tags --abbrev=0 2>/dev/null || git rev-list --max-parents=0 HEAD)
   git log --oneline "$last"..origin/main
   ```
1. Version: before 1.0, a breaking change (removed option, changed default, new error
   for a previously accepted command) bumps the minor version, anything else the patch.
   Ask when unclear.
1. Bump the manifests to `X.Y.Z` and check they agree:
   ```bash
   uv run python -c 'import json, sys
   for path in sys.argv[2:]:
       data = json.load(open(path))
       data["version"] = sys.argv[1]
       open(path, "w").write(json.dumps(data, indent=2) + "\n")
   ' X.Y.Z .claude-plugin/plugin.json .codex-plugin/plugin.json .cursor-plugin/plugin.json
   grep -h '"version"' .claude-plugin/plugin.json .codex-plugin/plugin.json .cursor-plugin/plugin.json
   claude plugin validate --strict .
   ```
   Add the previous tag to `previousVersions` in `context7.json`.
1. Check that `skills/`, `docs/` and `context7.json` rules still match the CLI and
   config keys in `src/pytest_uv/`.
1. Add a `## [X.Y.Z] - YYYY-MM-DD` section and its link to `CHANGELOG.md`: highlights,
   breaking changes with the migration, features, fixes. Leave out CI, test and
   dependency-only commits. The release workflow publishes that section as the GitHub
   release notes (`scripts/changelog_section.sh X.Y.Z`).
1. Commit the bump on a branch, run the unit tests and pre-commit on the changed files,
   and hand over. The maintainer tags (`git tag vX.Y.Z && git push origin vX.Y.Z`).

Never create or push a tag, publish to PyPI, or create a GitHub release yourself.
