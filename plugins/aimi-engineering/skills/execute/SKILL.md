---
name: execute
description: Execute pending Aimi stories in dependency waves and isolated worktrees. Use only when explicitly requested.
---

# Aimi execute

In Codex, resolve the plugin root as the parent of this skill's `skills/`
directory. Read `skills/aimi-workflow/SKILL.md` from that root and apply its
Codex runtime instructions. Then run the canonical `commands/execute.md`
procedure, including its applicable phase files, gates, and handoffs.

Use the input following this skill mention as the command arguments. Preserve
the supported arguments, including `--phase <N>`, `--base <branch>`, `--container`, and `--inline`.

Use native `spawn_agent` with the runtime `--dispatch-plan` settings for
each authorized delegation, including explicit models and efforts.
For each split coordinator use `workflow`. For every story use a fresh
`executor` worker in its assigned worktree with the story-executor brief.
Read `skills/aimi-workflow/story-recovery.md` before dispatch and apply
its result check before `mark-failed` or `cascade-skip`.
Resume the same worker for an unfinished attempt at the same story.
Never assign it another story. Preserve explicit inline execution.
