# Execute: Usage Validation Agent Surfaces

> Loaded by `commands/execute.md` when its `Applies when:` condition holds.
> Artifacts written under `.aimi/` follow the Artifact Language Rule in `${CLAUDE_PLUGIN_ROOT}/commands/references/user-communication.md`.

### Usage Validation Agent Surfaces

What the flat and phase usage-validation steps share about agent surfaces: whether a diff touched agent-facing files the plan never declared (a check and one question), which Environment sections a run needs when the agent part may be the only one, and how an agent-only run reaches the agent-consumer validator without a web environment. It decides nothing about a verdict and never aborts `/aimi:execute`; every end is a printed line the caller reads. Every Bash call is an isolated shell: re-resolve `AIMI_CLI` in each block. `jq` reads a pipe or a shell variable, never a file operand.

#### Check

Runs right after the caller's stored-record block, before this run records anything, so the stored part it reads is never one the run just wrote. It re-reads `usage-validation-required` and `usage-validation-get` (flat `--tasks-file`, phase `--feature --phase`) through pipes. Its inputs: `USAGE_CONTAINER` is the caller's `CONTAINER_MODE` (`true` in a phase), `USAGE_RUN_BRANCH` is `branchName` (flat) or `PHASE_BRANCH`, and `USAGE_START_COMMIT` is the commit an inline run started from when one is known, otherwise empty. The base of each diff is `USAGE_START_COMMIT`, else the branch's creation commit (the last line of `git -C <toplevel> reflog show --format=%H <branch>`), else `detect-default-branch --project <dir>`. Each project's directory is derived as the callers' `usage-exec:` lines derive it.

| `usage-agent-surface:` line | Meaning |
|---|---|
| `decision=skip` | agent-consumer charters exist, the skip is `disabled-by-operator`, or `members` is 0 |
| `decision=reuse kind=<k> reason=<r>` | the stored agent part is `skipped` with a reason starting `agent surface `, which only this entry writes; no diff was called |
| `decision=clean files= reason=<text>` | no agent-facing file in any project's diff; nothing to record |
| `decision=touched files=<list> reason=<text>` | a diff names agent-facing files; ask, then record |
| `decision=unable files= reason=<text>` | a refused diff or an unresolved base, the reason naming the project; nothing is recorded and the next run checks again |

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
AIMI_ROOT="[AIMI_ROOT]"
USAGE_RECORD_MODE="[flat or phase]"
RUN_TASKS_FILE="[the run's tasks file, flat only]"
USAGE_FEATURE="[FEATURE, phase mode only]"
USAGE_PHASE_ID="[PHASE_ID, phase mode only]"
USAGE_CONTAINER="[CONTAINER_MODE for a flat run, true for a phase]"
USAGE_RUN_BRANCH="[branchName for a flat run, PHASE_BRANCH for a phase]"
USAGE_START_COMMIT="[the commit an inline run started from, or empty]"
# usage-agent-surfaces-check:begin
if [ "$USAGE_RECORD_MODE" = "phase" ]; then
  USAGE_ANSWER=$("$AIMI_CLI" usage-validation-required --feature "$USAGE_FEATURE" --phase "$USAGE_PHASE_ID") || USAGE_ANSWER=""
  USAGE_REC_JSON=$("$AIMI_CLI" usage-validation-get --feature "$USAGE_FEATURE" --phase "$USAGE_PHASE_ID") || USAGE_REC_JSON="{}"
else
  USAGE_ANSWER=$("$AIMI_CLI" usage-validation-required --tasks-file "$RUN_TASKS_FILE") || USAGE_ANSWER=""
  USAGE_REC_JSON=$("$AIMI_CLI" usage-validation-get --tasks-file "$RUN_TASKS_FILE") || USAGE_REC_JSON="{}"
fi
usage_unable() { printf 'usage-agent-surface: decision=unable files= reason=%s\n' "$1"; exit 0; }
usage_ans() { printf '%s' "$USAGE_ANSWER" | jq -r "$1" 2>/dev/null; }
usage_rec() { printf '%s' "$USAGE_REC_JSON" | jq -r "$1" 2>/dev/null; }
USAGE_AGENT_N=$(usage_ans '.validators["agent-consumer"].charters // 0')
case "$USAGE_AGENT_N" in ''|*[!0-9]*) usage_unable "usage-validation-required gave no readable answer" ;; esac
USAGE_SKIPS=$(usage_ans '[.skipKind, .validators["agent-consumer"].skipKind] | map(. // "") | join(" ")')
USAGE_MEMBERS=$(usage_ans '.members // 0')
USAGE_SKIP=no
[ "$USAGE_AGENT_N" != "0" ] && USAGE_SKIP=yes
case "$USAGE_SKIPS" in *disabled-by-operator*) USAGE_SKIP=yes ;; esac
[ "$USAGE_MEMBERS" = "0" ] && USAGE_SKIP=yes
if [ "$USAGE_SKIP" = "yes" ]; then echo "usage-agent-surface: decision=skip"; exit 0; fi
USAGE_PART_STATUS=$(usage_rec '.record.validators["agent-consumer"].status // ""')
USAGE_PART_REASON=$(usage_rec '.record.validators["agent-consumer"].reason // ""')
case "$USAGE_PART_STATUS:$USAGE_PART_REASON" in
  skipped:"agent surface "*)
    printf 'usage-agent-surface: decision=reuse kind=%s reason=%s\n' "$(usage_rec '.record.validators["agent-consumer"].kind // "unable-to-evaluate"')" "$USAGE_PART_REASON"
    exit 0
    ;;
esac
USAGE_FILES=""
USAGE_PROJECTS=$(usage_ans '(.projects // ["."])[]')
[ -n "$USAGE_PROJECTS" ] || USAGE_PROJECTS="."
while IFS= read -r usage_project; do
  [ -n "$usage_project" ] || continue
  case "$usage_project" in
    .) usage_dir="$AIMI_ROOT" ;;
    *) usage_dir="$AIMI_ROOT/$usage_project" ;;
  esac
  usage_top=$(git -C "$usage_dir" rev-parse --show-toplevel 2>/dev/null || printf '%s' "$usage_dir")
  if [ "$USAGE_CONTAINER" = "true" ]; then usage_dir="$usage_top/.worktrees/$USAGE_RUN_BRANCH"; else usage_dir="$usage_top"; fi
  usage_base="$USAGE_START_COMMIT"
  [ -n "$usage_base" ] || usage_base=$(git -C "$usage_top" reflog show --format=%H "$USAGE_RUN_BRANCH" 2>/dev/null | tail -n 1)
  [ -n "$usage_base" ] || usage_base=$("$AIMI_CLI" detect-default-branch --project "$usage_dir" 2>/dev/null)
  [ -n "$usage_base" ] || usage_unable "project $usage_project: no base ref could be resolved"
  usage_out=$("$AIMI_CLI" usage-agent-diff --base "$usage_base" --project "$usage_dir") || usage_unable "project $usage_project: usage-agent-diff refused base $usage_base"
  usage_n=$(printf '%s' "$usage_out" | jq -r '.count // empty' 2>/dev/null)
  case "$usage_n" in ''|*[!0-9]*) usage_unable "project $usage_project: usage-agent-diff answered no count" ;; esac
  usage_list=$(printf '%s' "$usage_out" | jq -r --arg p "$usage_project" '[.files[].path | if $p == "." then . else $p + "/" + . end] | join(",")' 2>/dev/null)
  printf 'usage-agent-diff: project=%s base=%s count=%s files=%s\n' "$usage_project" "$usage_base" "$usage_n" "$usage_list"
  [ -n "$usage_list" ] && USAGE_FILES="${USAGE_FILES:+$USAGE_FILES,}$usage_list"
done <<USAGE_PROJECTS_EOF
$USAGE_PROJECTS
USAGE_PROJECTS_EOF
if [ -n "$USAGE_FILES" ]; then
  printf 'usage-agent-surface: decision=touched files=%s reason=agent surface touched in %s but not declared\n' "$USAGE_FILES" "$USAGE_FILES"
else
  echo "usage-agent-surface: decision=clean files= reason=no agent-facing file in the diff"
fi
# usage-agent-surfaces-check:end
```

#### Ask and record

After the caller's own record (or skip) is written, so this write lands last. Nothing here runs on `skip`, `clean` or `unable`. On `reuse` there is no question: the block writes the stored kind and reason back, since the caller's record may have replaced that part.

On `touched`, the kind and reason are:

- **`picker`:** one `Use **AskUserQuestion**` question showing the touched files; a decline or silence is A. **A** records `not-applicable` with `agent surface not applicable: the person confirmed <files> is not one`. **B**, or Other (typed, sanitized per `${CLAUDE_PLUGIN_ROOT}/commands/references/sanitization.md` Base Rules), records `unable-to-evaluate` with `agent surface declared by the person, not in the plan: <answer>`.
  ```choice
  What changes for you: this run changed files that an agent may call as a tool, which the plan never declared, and your answer decides whether the check is recorded as not applicable or as a tool it could not check.
  Are the changed files [files] a tool that an agent calls?
  Options:
  A — Not an agent tool (Recommended) — The plan declared none, and a decline or silence counts as this answer. If wrong, a tool agents call ships without being tried, and the record keeps saying not applicable.
  B — It is an agent tool — Records that the tool exists, was not in the plan and could not be checked, with your answer as the reason. If wrong, the record names a tool that does not exist; no code changes.
  Other — Type what the tool is, in your own words; it is recorded as the reason.
  ```
- **`agent`** (`${CLAUDE_PLUGIN_ROOT}/commands/references/interactivity.md`): ask nothing, log `agent-mode: agent-surface auto-recorded unable-to-evaluate` and record `unable-to-evaluate` with the check's reason, `agent surface touched in <files> but not declared`.

The block writes the agent part only through `--validator agent-consumer --status skipped --kind <k> --reason <r>`, then reads the combined record. When it is `skipped` the block prints `usage-validation: skipped (<kind>) — <reason>`, the line Step 5 and Write Handoff copy in place of the caller's; a combined `passed` or `failing` leaves the caller's line standing. A write that exits non-zero prints `usage-agent-surface: tooling-failed`, records nothing and leaves the caller's outcome unchanged.

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
USAGE_RECORD_MODE="[flat or phase]"
RUN_TASKS_FILE="[the run's tasks file, flat only]"
USAGE_FEATURE="[FEATURE, phase mode only]"
USAGE_PHASE_ID="[PHASE_ID, phase mode only]"
USAGE_SURFACE_KIND="[not-applicable or unable-to-evaluate; on reuse the stored kind]"
USAGE_SURFACE_REASON=$(cat <<'USAGE_SURFACE_REASON_EOF'
[the sanitized reason; on reuse the stored reason]
USAGE_SURFACE_REASON_EOF
)
# usage-agent-surfaces-record:begin
if [ "$USAGE_RECORD_MODE" = "phase" ]; then
  usage_verb=roadmap-record-usage-validation
  set -- --feature "$USAGE_FEATURE" --phase "$USAGE_PHASE_ID"
else
  usage_verb=usage-validation-record
  set -- --tasks-file "$RUN_TASKS_FILE"
fi
if ! "$AIMI_CLI" "$usage_verb" "$@" --validator agent-consumer --status skipped --kind "$USAGE_SURFACE_KIND" --reason "$USAGE_SURFACE_REASON" >/dev/null; then
  echo "usage-agent-surface: tooling-failed"
  exit 0
fi
USAGE_REC_JSON=$("$AIMI_CLI" usage-validation-get "$@") || USAGE_REC_JSON="{}"
if [ "$(printf '%s' "$USAGE_REC_JSON" | jq -r '.record.status // ""' 2>/dev/null)" = "skipped" ]; then
  printf 'usage-validation: skipped (%s) — %s\n' \
    "$(printf '%s' "$USAGE_REC_JSON" | jq -r '.record.kind // "unable-to-evaluate"' 2>/dev/null)" \
    "$(printf '%s' "$USAGE_REC_JSON" | jq -r '.record.reason // ""' 2>/dev/null)"
fi
# usage-agent-surfaces-record:end
```

#### Reachability

Run before the Environment, on the saved answer. It prints `usage-agent-parts: usage=<n> agent-consumer=<n> usage-required=<true|false>` and `usage-agent-env: sections=<all|serve|none>`. `all` is printed when the usage part is required with charters, `serve` when it is not but an agent project's `usage-recipe-get` answer records a `serve` (the block then also prints `usage-agent-env-project: <project>`), and `none` otherwise.

The caller runs the Usage Validation Environment in full on `all`; on `serve` only its Recipe, Bring-up, Poll and Origins sections (no Login and Browser), with `USAGE_PROJECT` the printed project; on `none` not at all. Its Tear Down runs only when Bring-up ran.

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
USAGE_ANSWER_FILE="[the usage-validation-answer path]"
# usage-agent-env:begin
USAGE_SAVED=$(cat "$USAGE_ANSWER_FILE")
usage_saved() { printf '%s' "$USAGE_SAVED" | jq -r "$1" 2>/dev/null; }
USAGE_N=$(usage_saved '[.charters[] | select((.validator // "usage") == "usage")] | length')
USAGE_AGENT_N=$(usage_saved '[.charters[] | select(.validator == "agent-consumer")] | length')
USAGE_REQ=$(usage_saved 'if (.validators.usage | type) == "object" then .validators.usage.required else .required end')
USAGE_REQUIRED=false
[ "$USAGE_REQ" = "true" ] && [ "${USAGE_N:-0}" != "0" ] && USAGE_REQUIRED=true
printf 'usage-agent-parts: usage=%s agent-consumer=%s usage-required=%s\n' "${USAGE_N:-0}" "${USAGE_AGENT_N:-0}" "$USAGE_REQUIRED"
USAGE_SECTIONS=none
USAGE_SERVE_PROJECT=""
if [ "$USAGE_REQUIRED" = "true" ]; then
  USAGE_SECTIONS=all
else
  USAGE_AGENT_PROJECTS=$(usage_saved '[.charters[] | select(.validator == "agent-consumer") | .project // "."] | unique | .[]')
  while IFS= read -r usage_project; do
    [ -n "$usage_project" ] || continue
    usage_serve=$("$AIMI_CLI" usage-recipe-get --project "$usage_project" 2>/dev/null | jq -r '.recipe.serve // empty' 2>/dev/null)
    if [ -n "$usage_serve" ] && [ -z "$USAGE_SERVE_PROJECT" ]; then USAGE_SERVE_PROJECT="$usage_project"; USAGE_SECTIONS=serve; fi
  done <<USAGE_PROJECTS_EOF
$USAGE_AGENT_PROJECTS
USAGE_PROJECTS_EOF
fi
printf 'usage-agent-env: sections=%s\n' "$USAGE_SECTIONS"
[ "$USAGE_SECTIONS" = "serve" ] && printf 'usage-agent-env-project: %s\n' "$USAGE_SERVE_PROJECT"
# usage-agent-env:end
```

#### Agent-only answer

When agent-consumer charters exist and the usage part is not required, or the Environment printed a `usage-env:` other than `ready`, the loop runs on a copy of the saved answer so the usage part is recorded as its own part (`unable-to-evaluate` through `usage-agent-record-parts`), not left unrecorded. The copy keeps only the `agent-consumer` charters and every other field, and sets `validators.usage` to `{required: false, charters: 0, skipKind, reason}`: the answer's own skip, or `unable-to-evaluate` with `environment: <usage-env-reason>` when the Environment failed. The copy is built in a shell variable and written from it. Hand the loop that file as the saved answer with empty `usage-browser:` and `usage-origins:`. With no agent-consumer charters, a non-`ready` Environment still skips the loop and keeps the caller's flag-less unable-to-evaluate write. `USAGE_ENV_OUTCOME` is `none` when the Environment did not run.

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
AIMI_ROOT="[AIMI_ROOT]"
USAGE_ANSWER_FILE="[the usage-validation-answer path]"
USAGE_ENV_OUTCOME="[ready, unable-to-evaluate, tooling-failed or none]"
USAGE_ENV_REASON="[the usage-env-reason: text, or empty]"
# usage-agent-only-answer:begin
usage_fail() { echo "usage-agent-only-answer: tooling-failed"; exit 1; }
USAGE_SAVED=$(cat "$USAGE_ANSWER_FILE") || usage_fail
case "$USAGE_ENV_OUTCOME" in
  ready|none)
    USAGE_SKIP_KIND=$(printf '%s' "$USAGE_SAVED" | jq -r '.validators.usage.skipKind // "unable-to-evaluate"' 2>/dev/null)
    USAGE_SKIP_WHY=$(printf '%s' "$USAGE_SAVED" | jq -r '.validators.usage.reason // "did not run"' 2>/dev/null)
    ;;
  *)
    USAGE_SKIP_KIND="unable-to-evaluate"
    USAGE_SKIP_WHY="environment: ${USAGE_ENV_REASON:-$USAGE_ENV_OUTCOME}"
    ;;
esac
USAGE_ONLY=$(printf '%s' "$USAGE_SAVED" | jq -c --arg k "$USAGE_SKIP_KIND" --arg r "$USAGE_SKIP_WHY" '.charters |= map(select(.validator == "agent-consumer")) | .validators.usage = {required: false, charters: 0, skipKind: $k, reason: $r}') || usage_fail
[ -n "$USAGE_ONLY" ] || usage_fail
USAGE_ONLY_FILE=$(mktemp "$AIMI_ROOT/.aimi/usage-required-agent-XXXXXX") || usage_fail
printf '%s\n' "$USAGE_ONLY" > "$USAGE_ONLY_FILE" || usage_fail
printf 'usage-agent-only-answer: %s\n' "$USAGE_ONLY_FILE"
# usage-agent-only-answer:end
```

A `tooling-failed` line makes the loop `tooling-failed`: the caller records it as the loop's outcome. The loop's re-check repeats bring-up with `--restart`; a run whose sections were `none` reports that rather than widening the loop.

#### Never

- Never record `accepted`, never ask when `decision` is not `touched`, and never overwrite a stored agent part that is not an `agent surface ` skip.
- Never call `project-groups`, and never read the Environment's or the loop's files directly: both are router entries.
