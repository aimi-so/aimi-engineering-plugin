---
name: deepen
description: Enrich existing Aimi task stories with research insights.
---

# Aimi deepen

In Codex, resolve the plugin root as the parent of this skill's `skills/`
directory. Read `skills/aimi-workflow/SKILL.md` from that root and apply its
Codex runtime instructions. Run the canonical `commands/deepen.md`
procedure with the input following this skill mention as `$ARGUMENTS`.
Keep all applicable gates and use native `spawn_agent` with the runtime
`--dispatch-plan` settings for each authorized delegation.

Preserve the optional tasks.json path and use the command's discovery
procedure when the path is omitted.
