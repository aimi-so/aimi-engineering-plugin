---
name: next
description: Execute the next pending Aimi story when explicitly requested.
---

# Aimi next

In Codex, resolve the plugin root as the parent of this skill's `skills/`
directory. Read `skills/aimi-workflow/SKILL.md` from that root and apply its
Codex runtime instructions. Run the canonical `commands/next.md`
procedure with the input following this skill mention as `$ARGUMENTS`.
Keep all applicable gates and use native `spawn_agent` with the runtime
`--dispatch-plan` settings for each authorized delegation.

Preserve `--base <branch>`, `--container` and `--inline`. Execute only the
next eligible story. Use a fresh `executor` for delegated execution.
