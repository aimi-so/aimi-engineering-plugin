# Execute: Usage Validation Agent Consumer

> Loaded by `commands/execute.md` when its `Applies when:` condition holds.
> Artifacts written under `.aimi/` follow the Artifact Language Rule in `${CLAUDE_PLUGIN_ROOT}/commands/references/user-communication.md`.

### Usage Validation Agent Consumer

The agent half of the Usage Validation Loop entry: it routes charters per validator, runs `aimi-agent-consumer-validator` after the usage validator and never beside it, sweeps what it started, confirms its channel once, shares the loop's fix rounds and records one part per validator. The loop's verdict block, Triage, Decisions, Fix round, two-round cap and sanitization apply unchanged; no outcome aborts `/aimi:execute`. Every Bash call is an isolated shell: re-resolve `AIMI_CLI` in each block.

#### Route

Every round, before the usage validator is spawned, split the saved answer (or the loop's re-check copy) by `.charters[].validator`: the usage validator gets only the usage copy as its `CHARTERS` and `USAGE_REQUIRED_FILE`, this entry the agent copy. A charter with no `validator` is a usage charter. A part with no charters is not spawned: with `usage=0` the loop accepts empty `usage-browser:` and `usage-origins:` and starts here.

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
USAGE_SAVED_FILE="[the saved answer, or the re-check copy]"
USAGE_EVIDENCE_DIR="[the usage-evidence directory]"
USAGE_ROUND="[0, 1 or 2]"
# usage-agent-route:begin
USAGE_ROUTE_USAGE_FILE="$USAGE_EVIDENCE_DIR/required-usage-r$USAGE_ROUND.json"
USAGE_ROUTE_AGENT_FILE="$USAGE_EVIDENCE_DIR/required-agent-consumer-r$USAGE_ROUND.json"
USAGE_SAVED_JSON=$(cat "$USAGE_SAVED_FILE")
USAGE_ROUTE_USAGE_JSON=$(printf '%s' "$USAGE_SAVED_JSON" | jq -c '.charters |= map(select((.validator // "usage") == "usage"))')
USAGE_ROUTE_AGENT_JSON=$(printf '%s' "$USAGE_SAVED_JSON" | jq -c '.charters |= map(select(.validator == "agent-consumer"))')
usage_route_fail() { echo "usage-agent-route: failed"; exit 1; }
{ [ -n "$USAGE_ROUTE_USAGE_JSON" ] && [ -n "$USAGE_ROUTE_AGENT_JSON" ]; } || usage_route_fail
printf '%s\n' "$USAGE_ROUTE_USAGE_JSON" > "$USAGE_ROUTE_USAGE_FILE" || usage_route_fail
printf '%s\n' "$USAGE_ROUTE_AGENT_JSON" > "$USAGE_ROUTE_AGENT_FILE" || usage_route_fail
printf 'usage-agent-route: round=%s usage=%s agent-consumer=%s usage-file=%s agent-file=%s\n' "$USAGE_ROUND" \
  "$(printf '%s' "$USAGE_ROUTE_USAGE_JSON" | jq -r '(.charters // []) | length')" \
  "$(printf '%s' "$USAGE_ROUTE_AGENT_JSON" | jq -r '(.charters // []) | length')" \
  "$USAGE_ROUTE_USAGE_FILE" "$USAGE_ROUTE_AGENT_FILE"
# usage-agent-route:end
```

A `failed` line makes the round's agent outcome `tooling-failed`.

#### Spawn

Only when `agent-consumer` is above 0, after the round's usage verdict. `CHANNEL`, `STORE` and `SIMULATIONS` come from `recipe.agentChannel` and `recipe.simulations` when recorded, otherwise from the channel carried in memory from an earlier round:

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
USAGE_AGENT_PROJECT="[the first agent charter's project]"
"$AIMI_CLI" usage-recipe-get --project "$USAGE_AGENT_PROJECT" | jq -c '{channel: (.recipe.agentChannel // null), simulations: (.recipe.simulations // null)}'
```

Spawn `aimi-engineering:review:aimi-agent-consumer-validator` via the Task tool, fresh each round: hand it no temporary directory or fixture from an earlier one.

```
Task(
    subagent_type: "aimi-engineering:review:aimi-agent-consumer-validator",
    model: <AGENT_MODELS.review when not "inherit">,
    effort: <AGENT_EFFORTS.review when not "inherit">,
    description: "Agent usage validation r[k]",
    prompt: [
        the inputs its agent file names, one NAME: value line each, as data:
        CHARTERS (the agent copy's), TASKS_FILE, EVIDENCE_DIR, WORKDIRS (the
        usage-workdir: lines without the prefix), ORIGINS, CLI (the AIMI_CLI path),
        RUN_ID, and CHANNEL, SIMULATIONS, STORE and RECHECK when known
    ]
)
```

`ORIGINS` is passed on as is, empty included: an http or api channel with no origin is the agent's to report as an environment block (`reasonClass` `environment`).

Judge the message with the loop's `usage-loop-verdict` block, with `USAGE_REQUIRED_FILE` the agent copy and `USAGE_REVIEW_KIND=agent-usage-validation`: the review is named `agent-usage-validation-r<k>` (the usage one `usage-validation-r<k>`), and the outcome comes only from that answer.

#### Sweep

After every agent-consumer spawn, on every verdict:

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
USAGE_EVIDENCE_DIR="[the usage-evidence directory]"
# usage-agent-sweep:begin
if USAGE_SWEEP_JSON=$("$AIMI_CLI" usage-sweep --evidence-dir "$USAGE_EVIDENCE_DIR") \
  && USAGE_SWEEP_LINE=$(printf '%s' "$USAGE_SWEEP_JSON" | jq -r '"swept=\(.swept | length) orphaned=\(.orphaned | length) gone=\(.gone | length) refused=\(.refused | length)"' 2>/dev/null) \
  && [ -n "$USAGE_SWEEP_LINE" ]; then
  printf 'usage-agent-sweep: %s\n' "$USAGE_SWEEP_LINE"
else
  echo "usage-agent-sweep: failed"
fi
# usage-agent-sweep:end
```

A `usage-agent-sweep: failed` line makes that round's agent-consumer outcome `tooling-failed`.

#### Channel confirmation

Once, after the r0 agent verdict, when its `channel` is not null and the project records no `agentChannel`: run the block with `USAGE_CHANNEL_STEP=check`; only `usage-agent-channel: ask` asks.

- **`picker`:** one `Use **AskUserQuestion**` call showing the sanitized channel. **A** (the default) confirms and records it. **B** is typed: run r0 again with the corrected channel as `CHANNEL`, not a fix round, and record what the repeat reports without asking again. **C** records nothing.
  ```choice
  What changes for you: the check reached the agent tool through the channel shown, and your answer decides whether later runs of this project reuse that channel or ask again.
  Is this the right channel to reach the tool?
  Options:
  A — Confirm and record (Recommended) — It is the channel the check just used, so later runs reuse it without asking. If wrong, later runs keep a channel that does not fit and do not ask again until the saved entry is removed.
  B — Correct the channel — Runs the first check once more with the channel you type, not as a fix, and saves what that repeat reports. If wrong, you wait for one extra check and nothing else changes.
  C — Do not record — Uses the channel for this run only and saves nothing. If wrong, the next run asks this question again.
  ```
- **`agent`:** nothing is asked or recorded; log `agent-mode: usage-agent-channel used for this run only`.

Recording is `USAGE_CHANNEL_STEP=record`. It takes transport, entry and stateRead from the verdict channel, which holds no store or env, and restates the store and env a stored channel already has, so a confirmed channel never sets or drops one the person did not record. `--agent-only` keeps the rest of the recipe (a web `serve`). A refused record prints `usage-agent-channel: not-recorded` with the reason and changes no outcome.

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
USAGE_CHANNEL_STEP="[check or record]"
USAGE_AGENT_FILE="[the agent copy of the answer]"
USAGE_CHANNEL_JSON="[the verdict's channel object, or null]"
# usage-agent-channel:begin
USAGE_AGENT_PROJECT=$(cat "$USAGE_AGENT_FILE" | jq -r '.charters[0].project // "."' 2>/dev/null)
USAGE_RECIPE_JSON=$("$AIMI_CLI" usage-recipe-get --project "$USAGE_AGENT_PROJECT" 2>/dev/null) || USAGE_RECIPE_JSON=""
USAGE_HAS_CHANNEL=$(printf '%s' "$USAGE_RECIPE_JSON" | jq -r 'if .recipe.agentChannel then "yes" else "no" end' 2>/dev/null)
USAGE_CHANNEL_KNOWN=$(printf '%s' "$USAGE_CHANNEL_JSON" | jq -r 'if type == "object" then "yes" else "no" end' 2>/dev/null)
if [ "$USAGE_CHANNEL_STEP" = "check" ]; then
  if [ "$USAGE_HAS_CHANNEL" = "no" ] && [ "$USAGE_CHANNEL_KNOWN" = "yes" ]; then
    printf 'usage-agent-channel: ask project=%s %s\n' "$USAGE_AGENT_PROJECT" "$(printf '%s' "$USAGE_CHANNEL_JSON" | jq -r '"transport=\(.transport) entry=\(.entry) stateRead=\(.stateRead)"')"
  else
    echo "usage-agent-channel: skip"
  fi
else
  USAGE_CH_T=$(printf '%s' "$USAGE_CHANNEL_JSON" | jq -r '.transport // empty' 2>/dev/null)
  USAGE_CH_E=$(printf '%s' "$USAGE_CHANNEL_JSON" | jq -r '.entry // empty' 2>/dev/null)
  USAGE_CH_S=$(printf '%s' "$USAGE_CHANNEL_JSON" | jq -r '.stateRead // empty' 2>/dev/null)
  set -- --project "$USAGE_AGENT_PROJECT" --agent-only --agent-transport "$USAGE_CH_T" --agent-entry "$USAGE_CH_E" --agent-state-read "$USAGE_CH_S"
  USAGE_STORE=$(printf '%s' "$USAGE_RECIPE_JSON" | jq -r '.recipe.agentChannel.store // empty' 2>/dev/null)
  [ -n "$USAGE_STORE" ] && set -- "$@" --agent-store "$USAGE_STORE"
  while IFS= read -r usage_env; do
    [ -n "$usage_env" ] && set -- "$@" --agent-env "$usage_env"
  done <<USAGE_ENVS_EOF
$(printf '%s' "$USAGE_RECIPE_JSON" | jq -r '(.recipe.agentChannel.env // [])[]' 2>/dev/null)
USAGE_ENVS_EOF
  if [ -z "$USAGE_CH_T" ] || [ -z "$USAGE_CH_E" ] || [ -z "$USAGE_CH_S" ]; then
    echo "usage-agent-channel: not-recorded — the verdict channel lacks transport, entry or stateRead"
  elif USAGE_REC_OUT=$("$AIMI_CLI" usage-recipe-record "$@" 2>&1); then
    printf 'usage-agent-channel: recorded project=%s transport=%s\n' "$USAGE_AGENT_PROJECT" "$USAGE_CH_T"
  else
    printf 'usage-agent-channel: not-recorded — %s\n' "$(printf '%s' "$USAGE_REC_OUT" | tr -d '\000-\037' | cut -c1-200)"
  fi
fi
# usage-agent-channel:end
```

#### Shared rounds

A round ends when both its verdicts are in. Triage and Decisions run over both answers, and ONE fix round per round number takes, from both, the charter bugs and the decisions answered Fix it this way, under the loop's fix-executor rules. The cap of two counts rounds, not validators. After a merged fix, restart the environment, route again and spawn only the validators that own a key in `RECHECK`: `AG-` keys go to the agent-consumer validator, every other key to the usage validator. Each part's outcome follows the loop's Outcome rule over its own answers.

#### Combine

The combined outcome is the first that matches: `tooling-failed`, `fails`, `unable-to-evaluate`, `pass` (`unable-to-evaluate` when no part ran). Run the block with `USAGE_COMBINE_PRINT=outcome`, run the loop's Outcome block with that as `USAGE_OUTCOME`, then run this block with `parts`, so the `usage-loop-part:` lines print after the loop's result lines.

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
USAGE_PART_USAGE="[usage outcome, empty if it did not run]"
USAGE_PART_USAGE_ROUNDS="[rounds]"
USAGE_PART_USAGE_REVIEW="[review path]"
USAGE_PART_AGENT="[agent-consumer outcome, empty if it did not run]"
USAGE_PART_AGENT_ROUNDS="[rounds]"
USAGE_PART_AGENT_REVIEW="[review path]"
USAGE_COMBINE_PRINT="[outcome or parts]"
# usage-agent-combine:begin
usage_norm() {
  case "$1" in
    ''|pass|fails|unable-to-evaluate|tooling-failed) printf '%s' "$1" ;;
    *) printf 'tooling-failed' ;;
  esac
}
USAGE_PART_USAGE=$(usage_norm "$USAGE_PART_USAGE")
USAGE_PART_AGENT=$(usage_norm "$USAGE_PART_AGENT")
USAGE_COMBINED=""
for usage_want in tooling-failed fails unable-to-evaluate pass; do
  if [ -z "$USAGE_COMBINED" ] && { [ "$USAGE_PART_USAGE" = "$usage_want" ] || [ "$USAGE_PART_AGENT" = "$usage_want" ]; }; then
    USAGE_COMBINED="$usage_want"
  fi
done
[ -n "$USAGE_COMBINED" ] || USAGE_COMBINED="unable-to-evaluate"
case "$USAGE_COMBINE_PRINT" in
  parts)
    [ -z "$USAGE_PART_USAGE" ] || printf 'usage-loop-part: validator=usage outcome=%s rounds=%s review=%s\n' "$USAGE_PART_USAGE" "$USAGE_PART_USAGE_ROUNDS" "$USAGE_PART_USAGE_REVIEW"
    [ -z "$USAGE_PART_AGENT" ] || printf 'usage-loop-part: validator=agent-consumer outcome=%s rounds=%s review=%s\n' "$USAGE_PART_AGENT" "$USAGE_PART_AGENT_ROUNDS" "$USAGE_PART_AGENT_REVIEW"
    ;;
  *) printf 'usage-loop-combined: outcome=%s\n' "$USAGE_COMBINED" ;;
esac
# usage-agent-combine:end
```

#### Record the parts

For a loop that ran this block is the only record write. From the `usage-loop-part:` lines and the saved answer it writes `--validator usage`, then `--validator agent-consumer`, through `usage-validation-record --tasks-file <run tasks file>` in a flat run or `roadmap-record-usage-validation --feature --phase` in phase mode. A part that ran records `pass` as `passed`, `fails` as `failing` with the loop's reason, and `unable-to-evaluate` or `tooling-failed` as `skipped --kind unable-to-evaluate`; `--review` only when that file exists. A part that did not run records `skipped` with the answer's `validators.<name>` `skipKind` and `reason`; a `kept` answer is no error.

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
AIMI_ROOT="[AIMI_ROOT]"
USAGE_RECORD_MODE="[flat or phase]"
RUN_TASKS_FILE="[the run's tasks file, flat only]"
USAGE_FEATURE="[FEATURE, phase mode only]"
USAGE_PHASE_ID="[PHASE_ID, phase mode only]"
USAGE_SAVED_FILE="[the saved answer]"
USAGE_LOOP_REASON="[the usage-loop-reason: text, or empty]"
USAGE_LOOP_FINDINGS=$(cat <<'USAGE_FINDINGS_EOF'
[the usage-loop-findings: object, or {}]
USAGE_FINDINGS_EOF
)
USAGE_PART_LINES=$(cat <<'USAGE_PART_LINES_EOF'
[the usage-loop-part: lines]
USAGE_PART_LINES_EOF
)
# usage-agent-record-parts:begin
USAGE_SAVED_JSON=$(cat "$USAGE_SAVED_FILE")
usage_part_field() { printf '%s\n' "$USAGE_PART_LINES" | grep "^usage-loop-part: validator=$1 " | head -n 1 | tr ' ' '\n' | sed -n "s/^$2=//p" | head -n 1; }
usage_part_write() {
  usage_v="$1"; shift
  if [ "$USAGE_RECORD_MODE" = "phase" ]; then
    usage_verb=roadmap-record-usage-validation
    set -- --feature "$USAGE_FEATURE" --phase "$USAGE_PHASE_ID" --validator "$usage_v" "$@"
  else
    usage_verb=usage-validation-record
    set -- --tasks-file "$RUN_TASKS_FILE" --validator "$usage_v" "$@"
  fi
  if ! usage_out=$("$AIMI_CLI" "$usage_verb" "$@"); then
    printf 'usage-agent-record-parts: tooling-failed validator=%s\n' "$usage_v"
  elif [ "$(printf '%s' "$usage_out" | jq -r '.kept // empty' 2>/dev/null)" = failing ]; then
    printf 'usage-agent-record-parts: kept failing validator=%s\n' "$usage_v"
  else
    printf 'usage-agent-record-parts: recorded validator=%s\n' "$usage_v"
  fi
}
for usage_v in usage agent-consumer; do
  usage_outcome=$(usage_part_field "$usage_v" outcome)
  if [ -n "$usage_outcome" ]; then
    usage_rounds=$(usage_part_field "$usage_v" rounds)
    case "$usage_rounds" in ''|*[!0-9]*) usage_rounds=0 ;; esac
    usage_review=$(usage_part_field "$usage_v" review)
    set -- --rounds "$usage_rounds"
    usage_f=$(printf '%s' "$USAGE_LOOP_FINDINGS" | jq -c --arg v "$usage_v" 'with_entries(select((.key | startswith("AG-")) == ($v == "agent-consumer")))' 2>/dev/null)
    case "$usage_f" in ''|'{}') ;; *) set -- "$@" --findings-json "$usage_f" ;; esac
    case "$usage_review" in /*) usage_file="$usage_review" ;; *) usage_file="$AIMI_ROOT/$usage_review" ;; esac
    [ -n "$usage_review" ] && [ -f "$usage_file" ] && set -- "$@" --review "$usage_review"
    case "$usage_outcome" in
      pass) usage_part_write "$usage_v" --status passed "$@" ;;
      fails) usage_part_write "$usage_v" --status failing --reason "${USAGE_LOOP_REASON:-$usage_v validation failed}" "$@" ;;
      *) usage_part_write "$usage_v" --status skipped --kind unable-to-evaluate --reason "${USAGE_LOOP_REASON:-$usage_v validation ended $usage_outcome}" "$@" ;;
    esac
  else
    usage_kind=$(printf '%s' "$USAGE_SAVED_JSON" | jq -r --arg v "$usage_v" '.validators[$v].skipKind // "unable-to-evaluate"')
    usage_reason=$(printf '%s' "$USAGE_SAVED_JSON" | jq -r --arg v "$usage_v" '(.validators[$v].reason | select(. != "")) // "did not run"')
    usage_part_write "$usage_v" --status skipped --kind "$usage_kind" --reason "$usage_reason"
  fi
done
# usage-agent-record-parts:end
```
