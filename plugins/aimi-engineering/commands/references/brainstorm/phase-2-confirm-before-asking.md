# Brainstorm: Phase 2 Confirm Before Asking

> Loaded by `commands/brainstorm.md` when its `Applies when:` condition holds.
>
> Artifacts written under `.aimi/` follow the Artifact Language Rule in `${CLAUDE_PLUGIN_ROOT}/commands/references/user-communication.md`.

## Phase 2 Confirm Before Asking

Research leaves its unsettled doubts in the `## Open Questions` section of its own file. This step checks each doubt against the cited file or the code before it becomes a question, so the user is asked only what could not be confirmed. It runs after Step 1c and before the Ask or Decide sort of `phase-2-questions.md`. Research conflicts from `phase-1-research.md` step 1c are not touched here: they stay candidate questions exactly as that step leaves them.

### Which files and entries

The files are the research files written this run: every path in `researchPaths`, plus the design-bundle research file when one was written. When no research file was written, or none holds an entry, this step does nothing and writes nothing.

Read each file's entries per `commands/references/research-open-questions.md` (heading, entry line, empty state, anchor). That file owns the format; do not restate it. The anchor of an entry is `<basename>:OQ<n>`, and it is working-memory bookkeeping only: it is never shown to the user.

### The check

Run the read-only `research-oq-check` verb of the plugin CLI once per research file, with the file path as its one argument. It writes nothing. It answers one JSON object per file: `checked` and an `entries` list, each entry carrying `anchor`, `status`, `name`, `cited`, `evidence` (`<path>:<line>: <text>` when found), and `tried`.

When it answers `checked: false` (no interpreter on the host), read that file's entries yourself per the reference above and treat each as `not-checkable`, with the entry's own `tried:` field as what was tried.

### Routing by status

Sanitize each doubt's text per `commands/references/user-communication.md` § Ask or Decide (the relayed-question rule) before it is shown or recorded.

- `settled`: the cited file holds the name. The doubt is closed without a question and recorded as settled, with the `<path>:<line>` of the evidence.
  - It still becomes a question when it touches an always-asked topic of § Ask or Decide (security, data, a new dependency, an interface others use, anything published) or when its answer would add or remove scope. The question states what the check found, with the `<path>:<line>`, and is composed per § Impact-First Choices.
- `contradicted`: the name is not where the research cited it. It becomes a question that shows both places: the cited location and the place the name was found.
- `not-found`, `not-checkable` or `refused`: it becomes a question that carries a line `Not confirmed: tried <what was tried>`, using the verb's `tried` value. Compose it per § Impact-First Choices. The line sits before the `Source:` line. The `Source:` line names the research file and the doubt in plain words and never shows the `OQ<n>` token.

### What this step hands on

Three working-memory lists, consumed by the steps after it, and a fourth that later steps fill:

1. `settledRecords`: one item per closed doubt: anchor, sanitized doubt text, `<path>:<line>`.
2. `researchDoubtCandidates`: one item per doubt that became a question, carrying its anchor and its verb status. They join the candidate pool before the Ask or Decide sort of `phase-2-questions.md`. The check is no evidence for the sort's third condition, so a doubt the check did not settle is decided alone only on the research consensus or code pattern that condition names, and the always-asked topics stay questions.
3. `settledByChecking`: one line per `settledRecords` item that was shown: what was settled and the `path:line` that settled it.
4. `researchDoubtRecords`: starts empty. Each research-doubt question the user answers (`[resolved: ...]`) or the sort decides alone (`[decided: ...]`) adds one item under its anchor.

### Showing the result

Interactively (`INTERACTIVE_MODE=picker`), the user first sees a `Settled by checking` list, in the reader's language and skipped when empty, one line per item (what was settled, the `path:line` that settled it). Then the `Decided without asking` list, then the remaining questions. There is no pause question between them. An item the user contests becomes a question. `phase-2-present-questions.md` owns the order of display.

In agent mode the check still runs and every `settled` entry is still recorded; no settled list is shown. Log exactly one line: `agent-mode: research-oq-check settled <S> of <N> research doubts`, where `<S>` counts the settled entries and `<N>` every entry of the research files. The remaining doubts follow the existing agent-mode rule of `phase-2-present-questions.md` and are not recorded.

### The Research Doubts record

This section is the one statement of the record form. `phase-4-pre-save.md` writes it and the plan side reads it.

- The brainstorm document carries a locked English section `## Research Doubts`, placed before `## Open Questions`, written only when it holds at least one line. The heading is never translated.
- One line per recorded doubt, shaped `- <basename>:OQ<n> <doubt text> [settled: <path>:<line>]`, `[resolved: <short English label>]` (the user answered) or `[decided: <short English label>]` (decided alone). The anchor is the first token and the suffix closes the line.
- The doubt text is sanitized per § Ask or Decide's relayed-question rule.
- Doubts left unanswered or deferred are not recorded here. The `## Open Questions` blocking gate of `phase-4-pre-save.md` never counts this section.
