# Execute: Phase Completion: Phase Usage Validation

> Loaded by `commands/execute.md` when its `Applies when:` condition holds.
> Artifacts written under `.aimi/` follow the Artifact Language Rule in `${CLAUDE_PLUGIN_ROOT}/commands/references/user-communication.md`.

### Phase Usage Validation

Runs after the Phase Visual Gate has fallen through and before Write Handoff, so a phase whose delivered product was never used for real cannot reach `completed`, and every skip says why. A split phase, or one with several participating repositories, is validated like any other: this section never calls `project-groups`, never reads `PHASE_SPLIT_MODE` and records no skip for "more than one repository". It never writes `handoff.md` and never sets the phase to `completed`. Agent surfaces (a diff that touched agent-facing files the plan never declared, the Environment sections an agent-only run needs, the agent-only answer) belong to the **Usage Validation Agent Surfaces** entry; this section names its blocks and pastes their printed lines.

Every Bash call is an isolated shell: re-resolve `AIMI_CLI` at the top of each block and carry nothing in shell variables between calls. The `Use **AskUserQuestion**` and agent-mode rules are `${CLAUDE_PLUGIN_ROOT}/commands/references/interactivity.md`; typed text is sanitized per `${CLAUDE_PLUGIN_ROOT}/commands/references/sanitization.md` Base Rules before it reaches `--reason`.

#### Is validation owed

One `usage-validation-required` call per run, read-only. The answer is saved to a file under `.aimi/` only when validation is owed.

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
FEATURE="[FEATURE]"
PHASE_ID="[PHASE_ID]"
AIMI_ROOT="[AIMI_ROOT]"
# usage-phase-required:begin
USAGE_ANSWER=$("$AIMI_CLI" usage-validation-required --feature "$FEATURE" --phase "$PHASE_ID") || USAGE_ANSWER=""
USAGE_REQUIRED=$(printf '%s' "$USAGE_ANSWER" | jq -r 'if (.required | type) == "boolean" then (.required | tostring) else "invalid" end' 2>/dev/null) || USAGE_REQUIRED=""
case "$USAGE_REQUIRED" in
  true|false) ;;
  *)
    echo "usage-validation: tooling-failed"
    "$AIMI_CLI" roadmap-release-claim --feature "$FEATURE" --phase "$PHASE_ID"
    exit 1
    ;;
esac
printf 'usage-validation-required: required=%s skipKind=%s surfaceSource=%s members=%s projects=%s charters=%s\n' "$USAGE_REQUIRED" \
  "$(printf '%s' "$USAGE_ANSWER" | jq -r '.skipKind // "none"')" \
  "$(printf '%s' "$USAGE_ANSWER" | jq -r '.surfaceSource // "none"')" \
  "$(printf '%s' "$USAGE_ANSWER" | jq -r '.members // 0')" \
  "$(printf '%s' "$USAGE_ANSWER" | jq -r '(.projects // []) | join(",")')" \
  "$(printf '%s' "$USAGE_ANSWER" | jq -r '(.charters // []) | length')"
if [ "$USAGE_REQUIRED" = "true" ]; then
  USAGE_ANSWER_FILE=$(mktemp "$AIMI_ROOT/.aimi/usage-required-XXXXXX") || { echo "usage-validation: tooling-failed"; "$AIMI_CLI" roadmap-release-claim --feature "$FEATURE" --phase "$PHASE_ID"; exit 1; }
  printf '%s\n' "$USAGE_ANSWER" > "$USAGE_ANSWER_FILE"
  printf 'usage-validation-answer: %s\n' "$USAGE_ANSWER_FILE"
else
  printf 'usage-validation-skip: kind=%s ask=%s reason=%s\n' \
    "$(printf '%s' "$USAGE_ANSWER" | jq -r '.skipKind // "unable-to-evaluate"')" \
    "$(printf '%s' "$USAGE_ANSWER" | jq -r '.askUndeclared // false')" \
    "$(printf '%s' "$USAGE_ANSWER" | jq -r '.reason // ""')"
fi
# usage-phase-required:end
```

A `usage-validation: tooling-failed` line (a non-zero exit, an empty answer or a `required` that is not a boolean) means the claim is released and the status is left `in_progress`. Report it as Could Not Run (below), write no `handoff.md` and skip directly to Step 5.

#### The stored record and the run values

Read the phase's stored record with `usage-validation-get` through a pipe, never by opening a file with `jq`. Set `USAGE_ANSWER_FILE` to the saved answer's path when validation is owed, and to an empty string otherwise.

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
FEATURE="[FEATURE]"
PHASE_ID="[PHASE_ID]"
AIMI_ROOT="[AIMI_ROOT]"
PHASE_BRANCH="[PHASE_BRANCH]"
USAGE_ANSWER_FILE="[the usage-validation-answer path, or empty]"
# usage-phase-stored:begin
USAGE_REC_JSON=$("$AIMI_CLI" usage-validation-get --feature "$FEATURE" --phase "$PHASE_ID") || USAGE_REC_JSON="{}"
printf 'usage-validation-stored: status=%s kind=%s\n' \
  "$(printf '%s' "$USAGE_REC_JSON" | jq -r '.record.status // "none"')" \
  "$(printf '%s' "$USAGE_REC_JSON" | jq -r '.record.kind // "none"')"
printf '%s' "$USAGE_REC_JSON" | jq -r '(.record.findings // {}) | to_entries[] | select(.value.status == "accepted") | "usage-validation-accepted: " + .key'
if [ -n "$USAGE_ANSWER_FILE" ]; then
  USAGE_SAVED=$(cat "$USAGE_ANSWER_FILE")
  printf 'usage-run: %s-phase-%s\n' "$FEATURE" "$(printf '%s' "$PHASE_ID" | tr . -)"
  printf 'usage-project: %s\n' "$(printf '%s' "$USAGE_SAVED" | jq -r '([.charters[] | select(.kind == "web")][0].project) // .projects[0] // "."')"
  printf '%s' "$USAGE_SAVED" | jq -r --arg b "$PHASE_BRANCH" '.projects[] | "usage-repo: " + . + "=" + $b'
  printf '%s' "$USAGE_SAVED" | jq -r '.projects[]' | while IFS= read -r usage_project; do
    case "$usage_project" in
      .) usage_dir="$AIMI_ROOT" ;;
      *) usage_dir="$AIMI_ROOT/$usage_project" ;;
    esac
    usage_top=$(git -C "$usage_dir" rev-parse --show-toplevel 2>/dev/null || printf '%s' "$usage_dir")
    printf 'usage-exec: project=%s root=%s branch=%s\n' "$usage_project" "$usage_top/.worktrees/$PHASE_BRANCH" "$PHASE_BRANCH"
  done
fi
# usage-phase-stored:end
```

`usage-run:` is the run key, `usage-repo:` is one repository value per participating project with `PHASE_BRANCH` as its container, and `usage-exec:` gives each group's `EXEC_ROOT` and `EXEC_BRANCH`. `EXEC_ROOT` is the phase container (`container-execution.md`'s Execution Context table), never the toplevel, where git refuses a fix round's `merge-all --into PHASE_BRANCH`. `usage-validation-stored:` and the `usage-validation-accepted:` keys are what a re-run reads.

Then run the **Usage Validation Agent Surfaces** entry's `usage-agent-surfaces-check` block, with `USAGE_RECORD_MODE=phase`, `USAGE_CONTAINER=true`, `USAGE_RUN_BRANCH` the `PHASE_BRANCH` above and an empty `USAGE_START_COMMIT`. Keep its `usage-agent-surface:` line for the Ask and record step below.

#### Skip ladder

**`required=true`:** go to Bring up and validate.

**`required=false`:** the answer's own `skipKind` and reason are recorded, except in the one case below that asks first.

- **`skipKind` is `not-applicable`, `askUndeclared` is true and the stored status is not `skipped`.** In picker mode ask one `Use **AskUserQuestion**` question; typed text is sanitized per `sanitization.md` Base Rules, and a decline or silence is A. **A** records `not-applicable`; **B** and **C**, or Other, record `unable-to-evaluate` with the answered surface in `--reason` (`usage surface declared by the person, not in the plan: <answer>`). In agent mode ask nothing, log `agent-mode: usage-surface auto-recorded not-applicable` and record `not-applicable`.
  ```choice
  What changes for you: the plan declared nothing a person can use, and your answer decides whether this check is recorded as not applicable or as a screen or tool it could not check.
  Does what this run delivered include a screen or tool that people can use?
  Options:
  A — Nothing to use (Recommended) — Matches the plan, which declared none, and is what an unattended run records. If wrong, something people use ships unchecked, and later runs reuse this answer without asking again.
  B — A web screen — Records that a screen exists which the plan never declared and could not be checked, with your answer as the reason. If wrong, the record names a screen that does not exist; no code changes.
  C — A command line — Records that a command exists which the plan never declared and could not be checked, with your answer as the reason. If wrong, the record names a command that does not exist; no code changes.
  Other — Type what people can use, in your own words; it is recorded as the reason.
  ```
- **A stored `skipped` record on the phase** answers that question already: reuse it with no question and no overwrite, print `usage-validation: skipped (<stored kind>) — <stored reason>` from the stored record and continue to Ask and record below, then Write Handoff.
- **`disabled-by-operator`** is never asked about.

Record the skip, then continue to Ask and record below and Write Handoff. A skip decided before the loop (disabled, no readable member, the undeclared-surface question, an Environment that did not come up with no agent-consumer charters in the answer) is written with this block, flag-less. The block prints the line Write Handoff copies verbatim; a record call that exits non-zero is `tooling-failed`, never recorded. An `unable-to-evaluate` skip never replaces a stored `failing` record: the writer answers `kept` and the block prints the kept line handled under Record the outcome.

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
FEATURE="[FEATURE]"
PHASE_ID="[PHASE_ID]"
USAGE_KIND="[not-applicable, unable-to-evaluate or disabled-by-operator]"
USAGE_REASON=$(cat <<'USAGE_REASON_EOF'
[the reason: the answer's, or the sanitized one for the undeclared surface]
USAGE_REASON_EOF
)
# usage-phase-skip:begin
if USAGE_OUT=$("$AIMI_CLI" roadmap-record-usage-validation --feature "$FEATURE" --phase "$PHASE_ID" --status skipped --kind "$USAGE_KIND" --reason "$USAGE_REASON"); then
  if [ "$(printf '%s' "$USAGE_OUT" | jq -r '.kept // empty' 2>/dev/null)" = failing ]; then
    printf 'usage-validation: failing — re-validation could not run (%s)\n' "$USAGE_REASON"
    "$AIMI_CLI" roadmap-set-status --feature "$FEATURE" --phase "$PHASE_ID" --status verification_failed
    "$AIMI_CLI" roadmap-release-claim --feature "$FEATURE" --phase "$PHASE_ID"
  else
    printf 'usage-validation: skipped (%s) — %s\n' "$USAGE_KIND" "$USAGE_REASON"
  fi
else
  echo "usage-validation: tooling-failed"
  "$AIMI_CLI" roadmap-release-claim --feature "$FEATURE" --phase "$PHASE_ID"
  exit 1
fi
# usage-phase-skip:end
```

#### Bring up and validate

1. Run the **Usage Validation Agent Surfaces** entry's `usage-agent-env` block on the `usage-validation-answer:` file. `sections=all` runs the **Usage Validation Environment** entry's bring-up, Poll, Origins and Login and Browser sections in full; `sections=serve` runs only its Recipe, Bring-up, Poll and Origins sections, with `USAGE_PROJECT` the printed `usage-agent-env-project:`; `none` runs none of it. The other inputs: `USAGE_RUN` is the `usage-run:` value, `USAGE_REPOS` is every `usage-repo:` value, `USAGE_SESSION` is `aimi-usage-<run key>`, and `USAGE_RESTART` is `true` exactly when `usage-validation-stored:` says `status=failing` (a re-validation on re-run) and `false` otherwise (`USAGE_PROJECT` is `usage-project:` on `all`).
2. Read its `usage-env:` line (`none` when no section ran). On `all`, `ready` goes to step 3. `unable-to-evaluate` goes to step 3 only when the saved answer holds agent-consumer charters (`usage-agent-parts: agent-consumer` above 0); otherwise it records a skip with the block above (`USAGE_KIND=unable-to-evaluate`, the reason `environment: <usage-env-reason, else the outcome>`) and the phase continues to Write Handoff, unless that block printed the kept `failing` line. `tooling-failed` is handled the same way and never runs the loop without an agent-consumer part.
3. When `usage-required=false`, or the Environment printed other than `ready`, run the entry's `usage-agent-only-answer` block (`USAGE_ENV_OUTCOME` the `usage-env:` word, `none` when no section ran) and use the file it prints in place of the saved answer, with empty `usage-browser:` and `usage-origins:`. Run the **Usage Validation Loop** entry. Its inputs, as that entry's Inputs and outputs section names them: that answer file, its `usage-browser:` and `usage-origins:` values, the run key and repositories handed to step 1, the `usage-validation-accepted:` keys as the accepted keys, and the run's `FEATURE`, `PHASE_ID`, `PHASE_MODE=true` and each group's `EXEC_ROOT` and `EXEC_BRANCH` from the `usage-exec:` lines. If the loop's re-check finds it ran with `sections=none`, report that.
4. Run the Environment's Tear Down only when its Bring-up ran, on every outcome except `fails` (`USAGE_VALIDATION_OUTCOME` is `passing` for `pass` and `skipped` otherwise). On `fails` the container and the server stay up for the person.

#### Record the outcome

For a loop outcome of `pass`, `fails` or `unable-to-evaluate`, the only record write is the **Usage Validation Agent Consumer** entry's `usage-agent-record-parts` block (`USAGE_RECORD_MODE=phase`, `USAGE_FEATURE`, `USAGE_PHASE_ID`, the answer file the loop ran on, `USAGE_LOOP_REASON`, `USAGE_LOOP_FINDINGS` the object after `usage-loop-findings:`, and the loop's `usage-loop-part:` lines). Any other outcome makes no record call. `USAGE_PARTS_STATUS` is `kept` when a `usage-agent-record-parts: kept failing` line printed, `failed` when the block exited non-zero and `ok` otherwise. Then paste the loop's lines into the block: `USAGE_LOOP_LINE` is the `usage-loop:` line, `USAGE_LOOP_REASON` the text after `usage-loop-reason:` (empty on `pass`). The block reads the line by field name, writes no record, and keeps the status change and the claim release.

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
FEATURE="[FEATURE]"
PHASE_ID="[PHASE_ID]"
USAGE_PARTS_STATUS="[ok, kept or failed]"
USAGE_LOOP_LINE="[the usage-loop: line, verbatim]"
USAGE_LOOP_REASON=$(cat <<'USAGE_LOOP_REASON_EOF'
[the text printed after usage-loop-reason:, or empty]
USAGE_LOOP_REASON_EOF
)
# usage-phase-record:begin
usage_loop_field() { printf '%s\n' "$USAGE_LOOP_LINE" | tr ' ' '\n' | sed -n "s/^$1=//p" | head -n 1; }
usage_tooling_failed() {
  echo "usage-validation: tooling-failed"
  "$AIMI_CLI" roadmap-release-claim --feature "$FEATURE" --phase "$PHASE_ID"
  exit 1
}
usage_failed_phase() {
  "$AIMI_CLI" roadmap-set-status --feature "$FEATURE" --phase "$PHASE_ID" --status verification_failed
  "$AIMI_CLI" roadmap-release-claim --feature "$FEATURE" --phase "$PHASE_ID"
}
USAGE_OUTCOME=$(usage_loop_field outcome)
USAGE_ROUNDS=$(usage_loop_field rounds)
USAGE_REVIEW=$(usage_loop_field review)
USAGE_ACCEPTED_N=$(usage_loop_field accepted)
case "$USAGE_ROUNDS" in ''|*[!0-9]*) USAGE_ROUNDS=0 ;; esac
case "$USAGE_OUTCOME" in pass|fails|unable-to-evaluate) ;; *) usage_tooling_failed ;; esac
[ "$USAGE_PARTS_STATUS" = "failed" ] && usage_tooling_failed
case "$USAGE_OUTCOME" in
  pass)
    printf 'usage-validation: passed — %s fix round(s), %s accepted\n' "$USAGE_ROUNDS" "${USAGE_ACCEPTED_N:-0}"
    ;;
  fails)
    usage_failed_phase
    printf 'usage-validation-verdict: failing review=%s\n' "${USAGE_REVIEW:-<not written>}"
    ;;
  unable-to-evaluate)
    if [ "$USAGE_PARTS_STATUS" = "kept" ]; then
      printf 'usage-validation: failing — re-validation could not run (%s)\n' "$USAGE_LOOP_REASON"
      usage_failed_phase
    else
      printf 'usage-validation: skipped (unable-to-evaluate) — %s\n' "$USAGE_LOOP_REASON"
    fi
    ;;
esac
# usage-phase-record:end
```

- **`usage-validation: passed — <summary>`** and **`usage-validation: skipped (<kind>) — <reason>`** are recorded; the phase falls through to Ask and record below, then Write Handoff, which copies the line verbatim, plus the loop's `usage-validation-stale:` line when one printed.
- **`usage-validation: failing — re-validation could not run (<reason>)`** — the writer kept the stored `failing` record (`kept`); the phase is `verification_failed` and the claim is released. Handle it as the failing verdict below.
- **`usage-validation-verdict: failing`** — recorded `failing` with the round count and each finding key's status (accepted decisions included, so they survive into the re-run), the phase is `verification_failed` and the claim is released. Report the review file, the findings the loop printed, and that re-running `/aimi:execute` validates again. Do **not** write `handoff.md`, do **not** run Mark Phase Completed, do **not** offer a PR, do **not** run Next Phase. Skip directly to Step 5.
- **`usage-validation: tooling-failed`** — nothing was recorded, the claim is released and the status stays `in_progress`. Report:

  ```
  ## Phase [PHASE_ID] Usage Validation Could Not Run

  Usage validation did not produce a usable verdict. This is NOT a finding that
  the product fails — nothing was proven either way.

  Phase status is unchanged (in_progress) and the claim is released. Re-run
  /aimi:execute -- usage validation runs again on the next pass.
  ```

  Do **not** write `handoff.md`, do **not** offer a PR, do **not** run Next Phase. Skip directly to Step 5.

#### Ask and record

Only when the phase falls through to Write Handoff, and the check printed `decision=touched` or `decision=reuse`: run the **Usage Validation Agent Surfaces** entry's Ask and record section (the question on `touched`, its `usage-agent-surfaces-record` block on both), after the record or skip above. When that block prints `usage-validation: skipped (<kind>) — <reason>`, that line replaces the one above for Write Handoff; a `usage-agent-surface: tooling-failed` line changes nothing. Report any `decision=unable` line.

#### Never

- Never write `handoff.md` and never set `completed`: Write Handoff and Mark Phase Completed own both.
- Never call `project-groups`, read `PHASE_SPLIT_MODE` or record a skip for "more than one repository".
- Never read the cited entries' files directly: the Usage Validation Environment, Loop, Agent Consumer and Agent Surfaces are router entries, read through their own `Read` lines.
- Never record `accepted` for an undeclared surface or a finding in agent mode, and never overwrite a stored `skipped` record to ask again.
