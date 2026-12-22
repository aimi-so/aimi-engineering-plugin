---
name: plan
description: Create an Aimi task plan from a feature description, including research, scope questions and story decomposition.
---

# Aimi plan

In Codex, resolve the plugin root as the parent of this skill's `skills/`
directory. Read `skills/aimi-workflow/SKILL.md` from that root and apply its
Codex runtime instructions. Then run the canonical `commands/plan.md`
procedure, including its applicable phase files, gates, and handoffs.

Use the input following this skill mention as the command arguments. Preserve
the supported arguments, including the feature description, `--phase <N>`, and `--non-interactive`.

Use native `spawn_agent` with the runtime `--dispatch-plan` settings for
each authorized delegation, including explicit models and efforts.
Use the prescribed research agents when applicable. In phase 3d start a
fresh `workflow` expander per story. Use `review` for the phase 3d.5 audit.

For interactive planning follow **Interactive decisions** in the runtime.
Ask one unresolved question at a time. At phase 3c show the numbered story
outline, waves and required warnings in chat before the picker. Preserve
all five actions (Approve, Rename, Add, Remove, Reorder) without a
recommendation. After edits, show the revised outline and ask again.
Wait for explicit approval of the current outline before phase 3d.
