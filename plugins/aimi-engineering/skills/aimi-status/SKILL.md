---
name: aimi-status
description: Report Aimi task execution progress for the current repository, including story states, dependencies and waves. Use when the user asks for Aimi status or invokes $aimi-engineering:aimi-status.
---

# Aimi status

Run the bundled CLI from the user's project directory. Resolve its absolute path
from this skill's loaded `SKILL.md` path. The plugin root is the parent of the
`skills/` directory. Append `scripts/aimi-cli.sh` to that root and use the
resulting path directly.

```bash
AIMI_HOST=codex bash "/absolute/plugin/path/scripts/aimi-cli.sh" status
```

Summarize the returned task title, counts by status, and the story IDs and titles
grouped by wave when present. Highlight failed stories and pending dependencies
when the output identifies them. If the CLI reports missing tasks, tell the user
it found no active Aimi task list. Report other CLI errors as returned.

For a roadmap, follow the roadmap sections of the bundled
`commands/status.md`. Use the explicit `status --tasks-file <path>` option to
read each referenced phase without changing the project's active task pointer.
Honor a user-supplied `--phase <id>` by rendering only that phase. Use
`find-tasks-all` and `roadmap-get` through the bundled CLI for discovery.

## Confirm completion

From the project root, use the explicit tasks file for the requested run or
the active path from `.aimi/current-tasks`. For a phase use the selected phase's
member files. Do not initialize a different session. If the active plan is
ambiguous, identify the plan before claiming completion.

Run `python3 "$AIMI_PLUGIN_DIR/scripts/codex_progress.py" "$TASKS_FILE"` with
the absolute plugin root and task path. This includes completed split siblings.
For separate plans in the same run, check each group once. Read the phase
record once when displaying a shared phase result.

Report implementation counts, individual verification counts, skipped IDs and
reasons, and usage status per project separately. Show failed or pending checks
by project and story. Only report full success if every group returns
`overall=passed` and all known required checks have finished successfully.
For `unconfirmed`, distinguish pending checks from missing evidence.
For `with-skips`, disclose what was skipped. Show `not-applicable` separately
with the recorded reason. A check outside the project's scope does not block
a passing result. On a read error, partial group,
unknown status or missing result, report validation as unconfirmed. Never
infer a passing validation from the number of completed stories.
