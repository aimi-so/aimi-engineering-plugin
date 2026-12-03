# Plan: Phase 1.8a: Confirm Before Asking

> Loaded by `commands/plan.md` when its `Applies when:` condition holds.
>
> Artifacts written under `.aimi/` follow the Artifact Language Rule in `${CLAUDE_PLUGIN_ROOT}/commands/references/user-communication.md`.

## Phase 1.8a: Confirm Before Asking

**Purpose:** a researcher leaves a doubt in its `## Open Questions` section when it could not settle the doubt itself, and some of those doubts a read of the cited file settles in seconds. This step checks each one with `research-oq-check` before the gate sorts and caps its questions, so the user is asked only about what the plugin could not settle itself, and can still contest what it did. The section format is `${CLAUDE_PLUGIN_ROOT}/commands/references/research-open-questions.md`; this file does not restate it.

**Where it runs:** inside Phase 1.8, after the gate has collected, deduplicated and sanitized the researcher entries, and before `Sort before the cap`. The entries are the ones in `openQuestions[]` whose `source` is `researchFile`.

**Step 1 — Check each research file.** Run the check once per path in `metadata.researchPaths`, plus every path value in `reusedResearch` when it is set. Replace `<researchPath>` with that one path; the block is repeated by you per path.

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
OQ_CHECK_JSON=$($AIMI_CLI research-oq-check "<researchPath>" 2>/dev/null) || OQ_CHECK_JSON='{"checked":false,"entries":[]}'
printf '%s\n' "$OQ_CHECK_JSON"
```

The verb is read-only. Each result entry carries `anchor`, `status`, `name`, `cited`, `evidence` and `tried`. Match a result to its `openQuestions[]` entry by `anchor` (`<basename>:OQ<n>`), never by position or text.

**Step 2 — Decide what is settled.** The `status` is one of five: `settled`, `contradicted`, `not-found`, `refused`, `not-checkable`.

- **Only `settled` resolves an entry.** It means the cited file holds the name, and `evidence` says where.
- **Not even `settled` when** the doubt touches an always-asked topic of `${CLAUDE_PLUGIN_ROOT}/commands/references/user-communication.md` § Ask or Decide (security, data, new dependencies, interfaces others use, anything published), **or** its answer would add or remove plan work. The second kind is left to the Phase 1.8 Scope-Pruning gates, unchanged: both verifiers refuse to settle a claim by a name search, and so does this step.
- **Every other case goes on to the sort**, carrying the verb's `tried` text so the question can say what was already looked at: the four other statuses, an entry no result matched, and every entry of a file whose answer was `checked: false` or whose call failed. For those the text is `could not be checked`.

**Step 3 — Show what was settled.** Show one `Settled by checking` list in chat, in the reader's language, before any question and before `Decided without asking`: one line per settled entry with what the doubt was, the answer, and the `path:line` that was read. No pause question follows it; the user contests an item by saying so. Skip the list when nothing was settled.

A contested item loses its record (remove its `oqDecisions[]` entry) and is asked like any other entry, **outside the cap**.

**Step 4 — Record.** Add one `oqDecisions[]` entry per settled doubt, keyed by anchor:

- `anchor`: `<basename>:OQ<n>`
- `source`: `researchFile:<basename>:OQ<n>`
- `text`: the sanitized doubt text
- `resolution`: `settled: <short English label>`
- `evidence`: the verb's `evidence`, capped at 2000 characters with `…` appended when it is cut. It is not re-checked before it is displayed or recorded.

Phase 1.8's dedup by anchor then skips these entries with no new logic. Settled entries never count against the 20-question cap: the cap counts only the entries left to ask.

**Agent-mode fallback:** when `INTERACTIVE_MODE=agent`, the check still runs and the settled entries are recorded. Emit exactly one log line:

```
agent-mode: phase-1.8a-confirm settled <S> of <N> doubts
```

where `<S>` is the entries recorded as settled and `<N>` the entries checked. Every other entry is deferred by Phase 1.8 as today.

**Nothing settled:** skip the list and record nothing; the gate sorts and asks exactly as before.

## The Question Every New Gate Must Answer

Per `${CLAUDE_PLUGIN_ROOT}/commands/references/context-budget.md` § The Question Every New Gate Must Answer. This step **measures** whether a name appears, as a fixed string, in the file the researcher cited. It **claims** only that the thing the doubt asks about exists there, and it settles nothing broader: a search that finds nothing proves nothing, so `not-found` is never a settlement, and the always-asked topics and plan-work doubts are kept out because a name's presence says nothing about them. The settlement is shown with its `path:line` and can be contested, so a wrong one is seen and not buried in the saved plan.
