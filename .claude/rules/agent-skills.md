---
paths:
  - "skills/**"
  - ".claude-plugin/**"
  - ".codex-plugin/**"
  - ".cursor-plugin/**"
  - "context7.json"
---

# Agent Skills and plugin manifests

`skills/<name>/SKILL.md` are the Agent Skills users install with
`/plugin marketplace add jirikuncar/pytest-uv` and `/plugin install pytest-uv@pytest-uv`
(Claude Code), or through `.codex-plugin/` and `.cursor-plugin/`.

- Frontmatter holds only `name` and `description` (the Agent Skills spec fields), so the
  skills also load outside Claude Code. `name` equals the directory name.
- The `description` says what the skill does and when to use it, with the words a user
  would type; it is all an agent sees before loading the skill.
- Commands are complete and copy-pasteable, and match the current CLI, config keys and
  error messages in `src/pytest_uv/`. A behaviour change updates the skills in the same
  commit.
- The four manifests and `context7.json` describe the same plugin. `version` appears
  in each `plugin.json` (not in the marketplace entry) and equals the release tag
  without `v`; bump them together (`.claude/skills/release`).
- `context7.json` `rules` are short facts for agents using pytest-uv, not instructions
  about this repository.
- Validate after editing: `claude plugin validate --strict .` and
  `python -m json.tool <file>` for each JSON file.
