# Plan: Phase 3d.5: Cross-Story DAG Audit, persistence, patch application and unresolved gate

> Loaded by `commands/plan.md` when its `Applies when:` condition holds.

### Persist audit-result.json

Only when the auditor answered with a fenced `json` block instead of writing the file (see the end of `phase-3d5-audit-spawn.md`): immediately after parsing it, use the `Write` tool to write the literal parsed object (`{patches, unresolved}`) to `<RUN_DIR>/audit-result.json`. When the auditor wrote the file itself, skip this step. story-merge deletes `RUN_DIR` on success — copy the file out before that point if you need it afterward.

### Patch Validation and Application

`apply-audit-patches` validates every patch, applies the survivors with one read and one atomic write per affected staging file, and stamps `audit-result.json` with `auditedIdx` (the staged idx set), `appliedAt` and `summary`, the counts story-merge copies into `metadata.auditSummary`. It enforces the idx lookup against the staged files only, a fixed op set per field (`dependsOn` takes `add`; `tasks` takes `add`, `replace` and `remove`; `notes` takes `add` and `replace`; `acceptanceCriteria`, `implementation.approach`, `implementation.verify`, `implementation.guardRails` and `gate.prompt` take `replace`; `implementation.files` takes `replace` and `remove`; `implementation.outputs` takes `add`, `replace` and `remove`), value sanitization (an `implementation.files` or `implementation.outputs` value is also judged by the shared path rule and dropped as `bad-path` when refused), the 10-patch cap per story and post-patch validation with per-patch rollback. A `matchValue` must equal one whole `tasks` element, criterion, guard rail, `implementation.files` or `implementation.outputs` entry or `notes` paragraph (a chunk between `\n\n---\n\n`) and match exactly one. For `implementation.verify` it is a substring that must occur exactly once; its value replaces only that substring and lands identically in every `guardRails` entry containing it, and the patch is dropped as `guardRails-out-of-sync` only when it leaves a rail that equalled a verify segment before it no longer doing so (a rail that was already broken before the patch never causes a drop), or as `verify-composition` when the new verify can swallow a failing line. Verify and guard-rail values are stored verbatim, never rewritten. Its report is `{applied, dropped, unresolved, capped, auditedIdx}`.

`dropped` holds one entry per patch the verb refused: `{storyIdx, field, op, reason}`, plus `trigger` (the injection matcher's rule name, never the offending value) when the matcher refused it. A `guardRails-out-of-sync` entry also carries `rails`: the ascending integer indices of the `guardRails` entries that patch newly broke, never one that was already broken and never any rail text; no other reason has that key. **Dropped patches are not counted as unresolved:** a dropped patch adds no `unresolved` entry, and the only entry the verb adds of its own is the `audit cap reached` notice.

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
AUDIT_REPORT=$($AIMI_CLI apply-audit-patches --staging-dir "$RUN_DIR" --result "$RUN_DIR/audit-result.json") || exit 1
printf '%s' "$AUDIT_REPORT" | jq -c '{applied, dropped, unresolved, auditedIdx}'
```

The line printed carries `applied` (patches landed), `dropped` (the entries above), `unresolved` (the count now on disk) and `auditedIdx`. Relay each `dropped` entry to chat in one line, `[plan] Phase 3d.5: patch dropped — story <storyIdx> <field> <op>: <reason>`, with ` (<trigger>)` appended when it has one and ` (rails <i,j>)` appended when it has `rails` (the indices joined by commas), so a finding the verb refused is visible even though it is not in `unresolved[]`. Read the merged `unresolved[]` array — the auditor's entries plus the verb's own — from `audit-result.json` with the Read tool; it becomes the working-memory `unresolved[]` list (schema `{storyIdx, message}`). A non-zero exit is an apply failure: take the Failure Fallback.

### Failure Fallback

When the auditor Task crashes, times out, neither writes `audit-result.json` nor returns a parseable fenced `json` block, `apply-audit-patches` exits non-zero in the apply step, or `<RUN_DIR>/consolidation.md` is still missing or empty after the consolidation step of `phase-3d5-audit-spawn.md`:

1. Sanitize the error string as Phase 3d retry does (strip `$(`, remove backticks, newlines to spaces, truncate to 500 characters).
2. Emit exactly one log line: `[plan] Phase 3d.5 audit failed: <sanitized error>; proceeding to story-merge without patches`
3. Replace `<RUN_DIR>/audit-result.json` with this stub. `auditedIdx` comes from the same `[0-9][0-9]-*.json` glob as the Skip Condition, so story-merge's gate passes it even though `apply-audit-patches` never ran:

```bash
AUDITED=$(find "$RUN_DIR" -maxdepth 1 -name '[0-9][0-9]-*.json' -type f | sed 's|.*/\([0-9][0-9]\)-.*|"\1"|' | sort | paste -sd, -)
printf '{"status":"audit-failed","auditedIdx":[%s],"patches":[],"unresolved":[{"storyIdx":"_audit","message":"audit failed - no patches applied"}]}\n' "$AUDITED" > "$RUN_DIR/audit-result.json"
```

4. Set `auditFailed = true` and use the stub's one `_audit` entry as the working-memory `unresolved[]`. No patch is applied; continue to the Unresolved Gate.

A retry (see the gate's **Run the check again** bullet) re-enters at the `consolidation.md` step of `phase-3d5-audit-spawn.md`, which reuses a non-empty `consolidation.md` and writes it only when missing or empty, then spawns the auditor. The stub stays in place and valid while the retry runs, so story-merge's gate still passes if the retry is cut short. On success the normal Persist audit-result.json and Patch Validation and Application steps replace it and the gate re-evaluates the new `unresolved[]`; on failure this section rewrites the stub. A retry never re-expands a story. Keep `auditRetries` (starts at 0, working memory beside `auditFailed`) and add 1 each time a retry starts.

### Agent-Mode Behavior

When `INTERACTIVE_MODE=agent` the audit runs normally; nothing is suppressed. Emit one interim log line, where N is the report's `applied` and M the length of the merged `unresolved[]` (`0` and `1` after a Failure Fallback):

```
[plan] agent-mode: phase-3d.5 ran with <N> patches, <M> unresolved
```

This count is interim: the Unresolved Gate below still decides what happens to a non-empty list. It never blocks an agent-mode run, but it is not silent either — every unresolved item is deferred with a recorded reason and flagged on its story.

### unresolved[] Forwarding

The working-memory `unresolved[]` list (`{storyIdx: string, message: string}`) is forwarded to Step 5 and Phase 4 after the Unresolved Gate. `storyIdx` is a zero-padded outline index or the reserved sentinel `"_audit"`, an audit-system entry (auditor failure, or a cap notice not tied to one story) that consumers must treat as non-indexable.

### Phase 3d.5 Unresolved Gate

**Fires once**, immediately after the `unresolved[]` list above is complete — the merged array `apply-audit-patches` left in `audit-result.json`, or the Failure Fallback's stub entry when that path fired instead. When `unresolved[]` is empty at this point — including every run where the Skip Condition fired (fewer than 2 staged stories, so nothing above ever populated the list) — this gate is a no-op: no AskUserQuestion, no log line, proceed straight to Phase 3e.

**Interactive mode.** When `unresolved[]` is non-empty, sanitize each entry's `message` using the same four-step regime the Step 5 `Audit warnings` bullets use (replace newlines/CRs with spaces, strip `$(`, remove backticks, truncate to 200 characters, append `…` on truncation). Present **one** AskUserQuestion covering the whole accumulated list at once — never a per-item loop. Each of the three questions below is a block, an English template translated at run time under the Adaptive Language Rule (`commands/references/user-communication.md`). Render every entry as a bullet `[storyIdx]: [sanitized message]` among the first block's question lines, between its opening line and its question line, so the person reads the findings inside the question:

**No question in this gate offers more than four options.** Only the stub's `status` field, `audit-failed`, selects the stub option set; The `_audit` sentinel alone never offers Run the check again, because `apply-audit-patches` also writes `_audit` entries for a malformed auditor entry and for the patch-cap notice.

**Without the stub, the first question offers exactly these four options, in this order:**

```choice
What changes for you: the check across your stories found the problems listed below, and your answer decides whether they become requirements now, stay flagged as open, or ship as they are.
[storyIdx]: [sanitized message]
…
What should the plan do about these findings?
Options:
Resolve (Recommended) — Fixing a finding now is quick and keeps it out of the build; you confirm or reword each fix. If wrong, a story gets a requirement you did not want; edit that story's acceptance criteria afterwards to remove it.
Defer as open — Every affected story is marked as having an open problem and planning continues. If wrong, the problem stays unfixed and the run asks you about it before building; you can remove the mark from the story's notes.
Apply anyway — Planning continues and the findings are neither fixed nor marked on the stories. If wrong, a real problem reaches the build unmarked; edit the stories or plan again to fix it.
Stop here — Leave this question without writing anything and choose what to do instead. If wrong, nothing is lost, because nothing was written.
```

**Stop here** opens a second question with exactly two options, `Change the story list` and `Abort`:

```choice
What changes for you: you are leaving the findings unanswered, so either you change the list of stories to remove their cause, or this planning run ends with nothing saved.
What do you want to do instead?
Options:
Change the story list (Recommended) — It keeps the stories already written and rewrites only the ones your change affects. If wrong, a changed story is written again and the check runs again; you can change the list again.
Abort — Planning stops before the task list is written and nothing is saved this run. If wrong, the stories written so far are discarded; running the plan again rebuilds them.
```

**With the stub** (`audit-result.json` is the stub and `auditRetries` is below 2) the prompt names the attempt number (`audit attempt <auditRetries + 1>`) and the one question offers four options: Run the check again (first), Defer as open, Change the story list and Abort. Resolve is not offered, because no finding exists to resolve, and Apply anyway is not offered, because shipping an unaudited plan without annotation is the failure this prevents:

```choice
What changes for you: the check across your stories did not finish (audit attempt <auditRetries + 1>), so the plan has no verdict on whether your stories fit together.
What should the plan do about the check that did not finish?
Options:
Run the check again (Recommended) — The check failed to run rather than finding a problem, so a repeat usually works and costs a little time. If wrong, it fails again; nothing is lost and these choices come back.
Defer as open — Every story is marked as not checked and planning continues. If wrong, problems between stories go unseen until the run asks about them; you can remove the mark from each story's notes.
Change the story list — Edit the list of stories and the check runs again on what changed. If wrong, a changed story is written again; you can change the list again.
Abort — Planning stops before the task list is written and nothing is saved this run. If wrong, the stories written so far are discarded; running the plan again rebuilds them.
```

After the second retry (`auditRetries` is 2) the stub gate falls back to the two-question form above, and Run the check again is no longer listed. The blocks are English templates, and every option label is shown in the reader's language, as `commands/references/user-communication.md` states; the English text here is the canonical form.

- **[Run the check again]:** add 1 to `auditRetries`, then re-enter the audit at the `consolidation.md` step of `phase-3d5-audit-spawn.md` as the Failure Fallback section describes: a non-empty `consolidation.md` is reused and never rewritten, no story is re-expanded, and a Failure Fallback caused by a missing or empty `consolidation.md` can recover here. Then run Persist audit-result.json and Patch Validation and Application on success, or the Failure Fallback on failure, and fire this gate again on the resulting `unresolved[]`. No `oqDecisions[]` entry is recorded for this choice.

- **[Resolve]:** Read `${CLAUDE_PLUGIN_ROOT}/commands/references/plan/phase-3d5-resolve.md` in full and follow it. It appends confirmed criteria through `apply-audit-patches --resolve`, appends the `oqDecisions[]` entries the verb returns, and builds `auditOpen` from the findings left open. Proceed to Phase 3e.

- **[Apply anyway]:** proceed straight to Phase 3e — no staging-file change, and no `auditOpen` element. Still record one `oqDecisions[]` entry per `unresolved[]` item:
  ```json
  {
    "anchor": "auditUnresolved:<storyIdx>",
    "source": "auditGate",
    "text": "<sanitized message>",
    "resolution": "applied"
  }
  ```
  `<storyIdx>` is the entry's own `storyIdx` value verbatim (a zero-padded index, or `_audit`). A reviewed-and-accepted finding gets the same paper trail a deferred one gets — mirroring the Phase 1.8 scope-pruning gates' own precedent of recording a CONFIRM outcome, not staying silent the way today's `Audit warnings` bullet does.

- **[Defer as open]:** ask nothing. Run the verb once with a fixed literal reason, a hardcoded string that is never re-sanitized:

  ```bash
  AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
  : "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
  $AIMI_CLI apply-audit-patches --staging-dir "$RUN_DIR" --result "$RUN_DIR/audit-result.json" --annotate-deferred --reason "deferred as open at plan review"
  ```

  It annotates the `notes` of each staged story an entry names with `[audit-deferred: unresolved — review before execution]` and the finding (an idx with no staged file is never annotated). When `audit-result.json` is the Failure Fallback stub (only its `status` of `audit-failed` marks it, never the `_audit` sentinel), every staged story gets a note that the cross-story audit did not run, and `annotated` lists every staged idx; any other `_audit` entry is recorded in `oqDecisions[]` only, with no story annotated, and the stub still yields one `auditUnresolved:_audit` decision and prints `{annotated, oqDecisions}`. Append every `oqDecisions[]` entry it returns to the working-memory `oqDecisions[]` — one per unresolved item, annotated or not. Set the working-memory `auditOpen` to one `{message, stories: [storyIdx]}` per `unresolved[]` entry, with `message` sanitized as above and `storyIdx` the entry's own value (a staged idx string or `_audit`, never a US-NNN id). A non-zero exit stops the plan here with `RUN_DIR` preserved; story-merge has not run. Proceed to Phase 3e.

- **[Change the story list]:** follow the section Edit Outline After Expansion in `commands/references/plan/phase-3c-outline-gate.md` (Read it first). When the edit changed something a story reads, it ends by re-running Phase 3d.5 in full, so this gate fires again on the new `unresolved[]`; an edit that changed nothing returns here with the findings as they were. It resets `auditRetries` to 0 and rewrites `consolidation.md` unconditionally (Run the check again does neither). No `oqDecisions[]` entry is recorded for this choice.

- **[Abort]:** stop plan generation before `story-merge` is invoked. `RUN_DIR` is preserved for inspection (never deleted on this path, matching the existing Phase 3e story-merge-failure convention). No `tasks.json` is written this run, `roadmap-set-status` is not called, and no `oqDecisions[]` entries are recorded for this gate.

**Agent-mode fallback:** when `INTERACTIVE_MODE=agent`, this gate never presents AskUserQuestion, and neither `Resolve` nor `Change the story list` exists. When `audit-result.json` is the stub (status `audit-failed`) and `auditRetries` is 0, first retry the audit once automatically, with one log line per attempt, `[plan] agent-mode: phase-3d.5 audit retry <auditRetries> of 1`; a second failure falls through to the auto-deferral below unchanged. It then auto-selects **Defer as open**, running the same `--annotate-deferred` call with the fixed system-authored reason `"agent-mode auto-deferral (no interactive review available)"` and `--agent-deferral` added, builds `auditOpen` as Defer as open does, and records `oqDecisions[]` as the interactive path. Emit exactly one log line:

```
agent-mode: phase-3d.5-unresolved-gate deferred <N> unresolved item(s); flagged <F> stories for review
```

where `<N>` is the count of `unresolved[]` entries and `<F>` is the length of the verb's `annotated` array.
