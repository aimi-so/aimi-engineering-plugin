---
name: open-pr
description: Open an Aimi pull request or merge an existing one on explicit request.
---

# Aimi open-pr

In Codex, resolve the plugin root as the parent of this skill's `skills/`
directory. Read `skills/aimi-workflow/SKILL.md` from that root and apply its
Codex runtime instructions. Run the canonical `commands/open-pr.md`
procedure with the input following this skill mention as `$ARGUMENTS`.
Keep all applicable gates and use native `spawn_agent` with the runtime
`--dispatch-plan` settings for each authorized delegation.

Preserve `--branch <name>` and `--merge [style]`. Only merge when the user
explicitly requests it. Apply host permissions to all forge actions.
