# Claude Code instructions

@../AGENTS.md

## Claude-specific

- Maintainer skills live in `.claude/skills/`: `/review` before handing a branch back,
  `/ship` to finish one, `/release` to prepare a release.
- Path-scoped rules in `.claude/rules/` load when you read a matching file.
- In a sibling git worktree, start Claude Code in that worktree so its rules apply.
