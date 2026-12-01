# Plan: Phase 0.5: Open Questions Resolution Gate

> Loaded by `commands/plan.md` when its `Applies when:` condition holds.

### Phase 0.5: Open Questions Resolution Gate

Collect open questions from two sources:

1. **Brainstorm-sourced OQs.** When a brainstorm doc was loaded in Phase 0,
   parse its `## Open Questions` section. Each line without a
   `[resolved: ...]`, `[deferred: ...]` or `[decided: ...]` suffix becomes an
   OQ entry with `source: brainstorm` and `anchor: <brainstorm path>:L<line>`.

2. **Spec-marker OQs.** When `businessSpecContent` or `designSpecContent`
   is non-null, scan each file line-by-line for markers matching the
   regex (case-insensitive):
       \[(a confirmar|TBD|to confirm|to be confirmed|to be defined)[^\]]*\]
   For each match, create an OQ entry with:
       - text: the full line containing the marker (trimmed)
       - source: businessSpec | designSpec
       - anchor: <spec path>:L<line>
   Markers inside fenced code blocks (between triple backticks) are skipped.

Merge both lists into `openQuestions[]`. Sort every entry first, before the
aggregate cap below, per `commands/references/user-communication.md` § Ask or
Decide: the three conditions and the always-asked topics decide which entries
are decided without asking and which are asked. The cap below then counts only
the entries left to ask.

For each entry without a resolution:
- Before the first question, show one `Decided without asking` list in chat, in
  the reader's language, with one line per decided entry (what, the answer, the
  reason) per § Ask or Decide; a contested item becomes a question. Record each
  decided entry in working memory `oqDecisions[]` keyed by anchor, with
  `resolution: "decided: <short English label>"`.
- Call AskUserQuestion for every remaining entry, written per
  `commands/references/user-communication.md` § Impact-First Choices: the header
  names the topic in at most 12 characters, the text opens with what changes for
  the user, and the `source` and `anchor` sit on a last line beginning `Source:`.
  The OQ text is rewritten into that shape, not relayed as written.
- When `prototypePaths` or `prototypeBlocks` is non-empty, compose the options per `commands/references/user-communication.md` § Prototype-First Options; only the option composition changes, and the OQ text is still rewritten as the bullet above says.
- Record the chosen option's short English label as the resolution in working
  memory `oqDecisions[]` keyed by anchor.
- For brainstorm-sourced OQs, also write the result back to the line in the
  brainstorm file via Edit: append `[decided: <short English label>]` for a
  decided entry and `[resolved: <short English label>]` for an answered one.
  Spec-marker OQs are NOT written back to the spec files (specs are
  source-of-truth artifacts owned by product/design, not editable plan state) —
  they are recorded only in `oqDecisions[]` and surfaced later in
  `metadata.decisions[]`.

Block Phase 1 until every entry has a resolution or `[deferred: ...]`.

Agent-mode fallback: auto-defer all entries (do not block).

**Aggregate cap:** if more than 20 marker-style OQs are detected, sort by
source (businessSpec before designSpec) then by line number, present the
first 20, and emit a single warning line listing the remaining anchors so
the user is aware they were skipped from interactive resolution.
