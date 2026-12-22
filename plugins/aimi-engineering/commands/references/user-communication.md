# User Communication

Shared reference for the wording, tone, and density of text a plugin command sends directly to the person running it — completion reports, chat explanations, and `AskUserQuestion` prompts. Apply the rules in this file wherever a command emits text meant for a human reader, not another agent.

**Consumed by:** `brainstorm.md`, `deepen.md`, `execute.md`, `open-pr.md`, `plan.md`, `references/interactivity.md`, `references/publish-confirmation.md`, and `references/visual-variants.md`, `references/plan/phase-0-open-questions-gate.md`, `references/plan/phase-1-8-open-questions-and-scope-gates.md`, `references/plan/phase-2-5-spec-flow-gap-gate.md` and `references/brainstorm/phase-2-questions.md` — the command files that currently cite this reference. That list is a separate statement from what this file governs: any command with an `AskUserQuestion` call site or a completion-report block, whether or not it is named above.

## Scope

In scope: completion reports, chat explanations, and `AskUserQuestion` prompts — any text a human reads and acts on.

Out of scope: text sent to subagents (Task spawn prompts). A spawn prompt optimizes for **sufficiency to a fresh-context agent** — a complete objective, output format, tool guidance, and stop condition an agent can act on without follow-up — not for human readability. Applying this file's density and jargon rules to a spawn prompt would strip context an agent needs, causing it to guess and redo work, which costs more than the words saved. Spawn prompts are governed by neither this file nor `AGENTS.md` (see Boundaries below) — see the Performance Guidelines in `plugins/aimi-engineering/CLAUDE.md` for prompt-construction rules instead.

A third category, neither in scope nor out of scope above: persisted artifacts — text written to disk that outlives the conversation (a brainstorm document, a `tasks.json` story, `handoff.md`, a roadmap phase field, a research document, and so on). Their language is decided by ownership, not by who is reading — see the `## Artifact Language Rule` section below.

### What Counts as a Real Example Source

Every "Before:" half below is real, quoted text — but not everything in a command file qualifies as a source. Only text actually **displayed to the human** counts: fenced-block literal templates and quoted `AskUserQuestion` question/option strings. Instructional prose addressed to the orchestrating LLM — the surrounding paragraphs that tell the model what to compute, when, and why — is dense by design; it is written for a model that reads once and acts, not a person who reads and re-reads. That prose must never be cited here as a violation. Every "Before:" half in this file passes this test: each is copied from a fenced block or a quoted question/option string, never from LLM-facing instructional prose.

## Boundaries

**Format vs. wording.** This file governs wording, tone, and density — never `AskUserQuestion` *format* (lettered A/B/C options, escape-hatch-last, 2-6 option count). Format is owned by `commands/references/interactivity.md`. When both apply to the same picker: the option letters, order, and count come from `interactivity.md`; the words inside each option come from here. The one exception is option A when a prototype was recorded, which `## Prototype-First Options` decides.

**Clarity vs. compression.** `AGENTS.md` governs a different, non-overlapping category: text an agent returns to its orchestrator (status updates, summary returns, progress reports, task confirmations). Its axis is token economy — shorter is better, fragments over sentences. This file's axis is human clarity, and the two sometimes pull in opposite directions: a compressed fragment that saves tokens for an orchestrator can read as a wall of jargon to a person. Neither file overrides the other — they govern different senders and different readers, and a command body can be correct under both at once only because they never apply to the same span of text.

**Spoken vs. stored.** The Adaptive Language Rule (above) follows the reader and governs spoken text — chat explanations, completion reports, and `AskUserQuestion` prompts. The Artifact Language Rule (below) follows ownership and governs stored text — what language a persisted file is written in. The two never collide: a completion report *about* a story is written in the person's language while the story text it describes stays in English, so both rules hold of the same moment at once.

## Jargon Carve-Out

Not all technical language is a violation. Sort any term into one of three buckets before treating it as a problem.

### Bucket 1 — Real, Searchable Proper Nouns: may appear unglossed

A name that points at one real, findable thing — a git concept, a CLI flag, a function name. A person can copy it into a search or a `--help` output and find exactly what it means.

Examples: `merge-base`, `--split full-stack`, `_story_merge_write_split`.

### Bucket 2 — Invented On-the-Spot Abstractions: gloss on first use, or don't use

A term coined for one explanation, documented nowhere else. Nobody can search for it; its only definition is whoever just said it.

Examples: "false root," "bipartition invariant," "token-aware." If a term like this must appear, gloss it in the same sentence on first use. If there is no room to gloss it, cut the term and say what it means instead.

#### Internal Terms

A term is internal when it names plugin machinery the user never creates, names or types. An internal term never appears in a fixed question or option; when one is unavoidable it goes only on a closing `Term:` line (see `## Impact-First Choices`). Matching is whole-word and case-insensitive. The bare word phase is allowed, and `Phase <digit>` means the word phase followed by a digit.

| Term | Why it is internal |
| --- | --- |
| `Pass 2` | A stage of the plan pipeline; the user never names it. |
| `expansion` | The step that turns an outline entry into a full story; internal to planning. |
| `story-merge` | A command-line step the plan runs on its own; the user never types it. |
| `staging` | Scratch files the plan writes between its stages; the user never opens them. |
| `OQ` | Shorthand for an open question; the user reads the question itself. |
| `researchConflict` | A field name in the plan data; the user sees the disagreement in plain words. |
| `specFlow` | The name of an analysis step; the user sees what it found. |
| `Phase <digit>` | A step number inside a command's own flow; the user's phases are named by their roadmap. |
| `foundation` | The name of the plugin's architecture-proposal step; the user says architecture. |
| `outline` | A plan file the user never creates, names or types. |
| `idx` | A position number inside the plan's own lists. |
| `bundle` | The plugin's name for detected design files; the user knows them as the design they handed over. |
| `handoff` | A file the plugin writes between phases; the user never creates or types it. |
| `wave` | A group of stories the executor runs together; the user never groups them. |
| `cascade` | The executor's rule for skipping dependent stories; internal control flow. |
| `gate` | A plugin checkpoint; the user sees the question it asks, not the checkpoint. |
| `sentinel` | A marker value inside the plugin's data; the user never types it. |
| `recipe` | A command the plugin records for itself; the user confirms a plain command. |
| `surface` | The plugin's label for what a run delivered to be used; the user names the screen or tool. |

Allowed words: story, phase, plan, branch, roadmap, brainstorm, prototype, commit, test, pull request, audit.

Audit stays allowed because the user types it as a command (`/aimi:design:audit`) and it is plain English.

### Bucket 3 — Internal ALL-CAPS Code Symbols: classify into Bucket 1 or 2, never leave unclassified

Being real code doesn't put an ALL-CAPS symbol in Bucket 1 — the test is whether a person outside this codebase would recognize it or search for it, not whether it exists in the source.

- `PHASE_SPLIT_MODE`, `CONTAINER_MODE` — **Bucket 2.** Internal state flags meaningful only to the orchestrating command's own control flow, not names a person would recognize or search for. A completion report should say "the stories ran as separate splits, one per output file," never surface the variable name.
- `--split full-stack` — **Bucket 1**, even though it is also a literal CLI flag: it is documented in `aimi-cli.sh`'s own help output and in `plugins/aimi-engineering/docs/dev/planning-verbs.md`, so a person can search and find it.

The dividing question for any ALL-CAPS symbol: would a person outside this codebase recognize it or successfully search for it? If yes, Bucket 1. If it only means something inside this plugin's own control flow, Bucket 2 — gloss it or cut it before it reaches the human.

## Adaptive Language Rule

The plugin's user-facing output language follows whatever language the person is writing in — Portuguese in, Portuguese out; English in, English out. A command that hardcodes a single language into a completion report or an `AskUserQuestion` prompt is a defect under this rule, regardless of which language is hardcoded.

This file does not fix any existing hardcoded-language call site — that is separate, follow-up work. It states the rule here so future text, and future fixes, have something to point at.

## Prototype-First Options

When a prototype was recorded (a brainstorm `prototype:` entry, or a non-empty `prototypePaths` in plan) and an option matches the prototype's behaviour, that option is option A and carries a recommended label in the reader's language. Every other option names in its description what of the prototype it drops. A question about internal structure the prototype does not show keeps the follow-existing-pattern option-A rule. With several prototypes, the reference is the one the brainstorm recorded last (the kit or the chosen variant). A chosen departure is recorded in `metadata.prototypeSuperseded` in plan (see `phase-4-metadata-context.md`) and in the brainstorm document's decision record in brainstorm.

## Impact-First Choices

Every fixed question the plugin asks says what changes for the person before it asks, recommends one option with its reason, and states each option's cost and undo. The wording follows this section; the letters, order and count of options stay with `commands/references/interactivity.md` (see Boundaries), and `(Recommended)` is wording that never reorders anything: option A is still the option agent mode picks.

- **Opening line.** The first question line opens with what changes for the user, in the reader's language, before any other text.
- **One recommendation.** Exactly one option carries a `(Recommended)` suffix, wherever it already sits, and its description starts with the reason for the recommendation. When a prototype was recorded, `## Prototype-First Options` still decides: the prototype-matching option stays option A with the suffix, a differing research view goes in its reason, and every other option names in its description what of the prototype it drops while its label stays 1-5 words.
- **Label and description.** An option's label (1-5 words) names the result. Its description says what is lost if the choice is wrong and whether it can be undone, and how.
- **Consent questions.** A question that asks permission to push, publish or open a pull request states what will happen and marks no option as recommended.
- **Exemptions.** The escape hatch (`Other`) and the actions of an edit loop (`Adjust`, `None - show again`) carry no recommendation, cost or undo text.
- **Internal terms.** An unavoidable term from `#### Internal Terms` goes only on a closing `Term:` line that glosses it, never in the question or an option.

Worked example, an English template translated at run time:

```choice
What changes for you: the plan either builds on your current sign-in screen or replaces it, and that decides what you review before merging.
Which sign-in screen should the plan build on?
Options:
A — Keep current screen (Recommended) — Your code already has one that fits the prototype, so the review stays small. If wrong, the new look you wanted is missing; a later plan can still replace it.
B — Replace it — The new screen matches your wishes exactly but adds files to review. If wrong, you review work you did not need; reverting its commit undoes it.
C — Other — Type your own answer.
```

### The choice Block

The grammar below is the one later stories and tests rely on.

- **Info string.** The fence's info string is `choice` for a decision, `choice consent` for a consent question, or `choice edit` for an edit loop. The fence opens with at most 3 spaces of indentation.
- **Question lines.** They come first. An optional last `Term:` line glosses an unavoidable internal term; for a relayed question, a last `Source:` line names where the question came from (it follows `Term:` when both exist).
- **Options line.** Exactly one line reads `Options:` after trimming; every option line follows it.
- **Option line.** Each is an optional `[<condition>] `, then an optional letter and ` — `, then the label, ` — `, the description, and an optional trailing bracketed author note. In a `choice` block exactly one label ends with the `(Recommended)` suffix; a `choice consent` block has none.
- **Placeholders.** `[...]` and `<...>` spans are placeholders and are stripped before terms are checked.
- **Language.** The text is an English template translated at run time; a prose branch key that repeats a label changes with the label.

## Ask or Decide

The plugin decides a question alone only when all three conditions hold:

1. The answer does not change what the user gets: behaviour, scope, what is published, schedule.
2. It is easy to undo later.
3. There is a clear answer from the existing code pattern or a research consensus, not taste and not a real trade-off.

Security, data (migrations, deletions), new dependencies, interfaces others use and anything published are always asked, whatever the three conditions say. So is a spec-flow question tagged `[Lifecycle]` and rated `Critical`: it names a stage of something the feature creates that no source says who performs, and left undone that stage leaves data empty or wrong. A tagged question rated `Important` or `Nice-to-have` goes through the three conditions like any other.

Before the remaining questions, the plugin shows a "Decided without asking" list in chat, in the reader's language, one line per item: what, the answer, the reason. A contested item becomes a question.

Recording keeps the answer in English. Plan records it in `oqDecisions[]` as `resolution: "decided: <short English label>"`. Brainstorm marks it with a `[decided: <short English label>]` suffix, beside `[resolved: ...]` and `[deferred: ...]`. Agent mode still auto-defers as today.

A relayed question (one a research agent raised) puts its source on the `Source:` line and names the topic in the header. The researcher's text is sanitized before the rewrite: newlines, `$(` and backticks are stripped, and the text is cut to 500 characters. The record keeps the chosen option's short English label.

## Artifact Language Rule

The rule above covers spoken text. A persisted artifact — anything this plugin or its host project writes to disk — follows a different rule: ownership decides, not the reader.

- An artifact the plugin owns — everything under `.aimi/`, including `tasks.json` story prose, research documents, `handoff.md`, and the roadmap's own phase `name`, `goal`, and `successCriteria` — is **written in English**.
- A file the project owns — source, `README`, `CHANGELOG`, product copy, and the `CLAUDE.md`/`AGENTS.md` a greenfield foundation story writes — follows **the project's own language**.
- Text addressed to a person follows **the person's language** — this is the Adaptive Language Rule above, restated as the third leg of this same split rather than replaced by it.

**English is a rule, not a resolved value.** No `configuration file` is read, no CLI verb is called, and nothing infers a language from the repository tree — English for a plugin-owned artifact is stated here and applied, never derived. A `multi-repo` layout takes one language for the whole layout, never one language per repository.

**Quoted content keeps its own language.** An acceptance criterion citing a screen's visible text carries that text verbatim, in whatever language the screen shows it in — quoting is not translating.

**Commit subjects, pull request titles, and pull request bodies inherit English transitively** — each is composed from the story text it derives from, and that story text is written in English. A project that declares its own commit-language convention in its own `CLAUDE.md` keeps that convention; this rule yields to a project's explicit choice about its own commit history.

**Some text is a contract, not prose, and is never translated in any language.** The five `handoff.md` section headings (`## Decisions Made`, `## Artifacts Created`, `## Deviations`, `## Deferred Items`, `## Contracts Delivered`), the research documents' `## Verified` heading, the artifact identity copied verbatim from `roadmap.json` into `## Artifacts Created`, the `verification-evidence:` line, the `verification-skipped:` line, every JSON key, every status token, and every derived slug, directory, and branch name stay exactly as written, whatever language surrounds them, because something downstream greps for the literal string. The cost of getting this wrong is concrete: `roadmap.py` refuses a handoff write outright when `## Artifacts Created` is absent.

**Retroactive migration is out of scope.** An artifact already written in another language before this rule existed is not rewritten because of it; readers already tolerate both — `tasks.py`'s `DECISIONS_HEADING_RE` matches a decisions heading in English or in Portuguese for exactly this reason.

## Before/After Pairs

Convention: every "Before:" below is real, quoted verbatim text with a citation: a `file:line` pointer, a `<commit>:<file>:<line>` pointer when the live text has since been rewritten (the commit is a merge base on the default branch, so it stays reachable after a squash merge), or "session-sourced" when drawn from the assistant's own chat messages in the session that motivated this file (the repo persists no chat transcript, so no `file:line` exists for those). An "After:" is either an authored rewrite of that same passage, written for this file, or a copy of live text cited as `<file>:<line>`; an After citing a live location is checked against that location by `scripts/tests/test_choice_examples.py`, so it cannot describe a fix that was not applied. Each pair addresses exactly one problem: density (too many facts packed into too few sentences) or untranslated jargon (an unglossed Bucket 2 term).

### 1. Stories that failed to write

Before: `9da8db6945f3:plugins/aimi-engineering/commands/references/plan/phase-3d-validate-retry.md:58`
```
Pass 2 expansion failed for N story(ies):
<list of failed idx + title>
  held back, never spawned: <idx + title> (producer <idx> failed)   [one line per held-back entry, beneath its producer]
Options:
  Skip failed — proceed to story-merge without them
  Retry with hint — provide additional context for failed stories, then re-expand
  Abort — stop plan generation
  Edit outline — change the outline and re-expand only what the edit affects   [interactive mode only]
```

After: `plugins/aimi-engineering/commands/references/plan/phase-3d-validate-retry.md:68`
```
What changes for you: N of your planned stories could not be written, so the plan either tries them again, leaves them out, or stops, and that decides which planned work reaches your task list.
Stories that failed: <list of failed idx + title>
Not started because they need a story that failed: <idx + title> (needs <idx>)
How should the plan handle the stories that failed?
Options:
Retry with more detail (Recommended) — Without a retry the failed stories and every story that needs them leave the plan, and one more try with extra context from you is the cheapest way to keep them. If wrong, you spend a round on stories that may fail again; nothing is written yet, so every other option is still open afterwards.
Continue without them — Planning goes on with the stories that were written. If wrong, the failed stories and the stories that need them are missing from your task list; running the plan again brings them back.
Abort — Planning stops and no task list is written this run. If wrong, the stories that did succeed are discarded too; running the plan again starts over.
Change the story list — Edit the list of planned stories and only the stories your change affects are written again. If wrong, a story you reword or remove is no longer planned the way it was; you can change the list again.  [interactive mode only]
```

Checkable: `scripts/tests/test_choice_examples.py` checks that the After equals the live `choice` block at its cited line and that the Before equals the text at the cited commit; it fails when the live block drifts from the After.

### 2. Reviewing the proposed architecture

Before: `9da8db6945f3:plugins/aimi-engineering/commands/references/plan/phase-1-9-decision-and-recording.md:29`
```
[foundationMode=greenfield] Accept — use the proposed architecture
[foundationMode=brownfield] Accept — capture the existing conventions
Adjust — describe changes
Skip — plan without a foundation
```

After: `plugins/aimi-engineering/commands/references/plan/phase-1-9-decision-and-recording.md:31`
```
What changes for you: the plan either builds on an architecture proposed for this new project or leaves each story to choose its own layout, and that decides how consistent the new code is.
Should the plan use the proposed architecture?
Options:
Accept (Recommended) — The project is new, so one shared architecture now keeps every story consistent. If wrong, stories follow a layout you would not have picked; nothing is written until the stories run, and planning again changes it.
Adjust — Describe your changes and the proposal is redrafted before you decide.
Skip — Plan without reviewing the proposed architecture first. If wrong, each story picks its own layout and the code may end up inconsistent; planning again brings the proposal back.
```

Checkable: `scripts/tests/test_choice_examples.py` checks that the After equals the live `choice` block at its cited line and that the Before equals the text at the cited commit; it fails when the live block drifts from the After.

### 3. Untranslated jargon — outline warning preamble

Source: `plan.md:1633-1635`.

Before:
```
[warn] outline:<idx>: summary too short (<N> chars) — expand to clarify scope.
[warn] outline:<idx>: path token '<token>' not found in File References — verify coverage.
[warn] ... and N more entries with potential outline gaps.
```

After:
```
Story <idx>'s summary is short (<N> chars) — consider adding more detail.
Story <idx> mentions '<token>', but no source file covers it yet — worth checking.
... and N more stories worth a second look.
```

Checkable: grep the block for `outline:|File References|path token` — zero matches; each line names the story and the concern, not the internal identifier.

### 4. Density — merge-conflict report

Source: `references/execute/paired-split-merge-and-continue.md`, Merge Split Branches Into the Phase Branch.

Before:
```
MERGE CONFLICT while merging phase [PHASE_ID]'s split branches into [PHASE_BRANCH].
Split branches merged: [one line per active split branch]
Conflicting files:
[conflict output from merge-all]

Resolve the conflict on branch [PHASE_BRANCH] in [PHASE_CONTAINER_PATH] and re-run
`/aimi:execute` to continue. Every split file's stories are already marked complete —
re-running will not re-execute them, only retry this merge and the phase-completion
checks that follow it.

The phase container [PHASE_CONTAINER_PATH] itself — and any live dev server running
inside it — is left untouched by this failure; only the split worktrees above are
removed.
```

After:
```
Merge conflict — phase [PHASE_ID]'s split branches don't merge cleanly into [PHASE_BRANCH].

Split branches merged: [one line per active split branch]

Conflicting files:
[conflict output from merge-all]

To fix:
1. Resolve the conflict on branch [PHASE_BRANCH] in [PHASE_CONTAINER_PATH].
2. Re-run `/aimi:execute`.

Nothing else is affected: your stories are already marked complete, and the phase
container (including any running dev server) is untouched. Re-running only retries
this merge.
```

Checkable: count instruction-plus-justification sentences — before has two sentences that each carry an instruction and a separate justification clause together; after gives each its own line or numbered step.

### 5. Density — session-sourced chat explanation

Source: session-sourced — reconstructed from the brainstorming session that motivated this file; no `file:line` citation exists, since the repo persists no chat transcript.

Before:
```
I found that the reference directory has 10 files totaling 1,425 lines with
cli-path-resolution.md at 248 and visual-variants.md at 386 being outliers, and the
shared structural shape across all of them is an H1 title followed by an opening
paragraph starting "Shared reference for" and ending with an "Apply wherever"
instruction, plus an optional bold Consumed-by line, and before/after pairs are rare
— the only instance is in scope-contexts.md:75-76 — so the new file should synthesize
AGENTS.md's Before/After shape with that Good/Bad pair instead of copying an existing
file wholesale.
```

After:
```
The reference directory has 10 files, 1,425 lines total. Two outliers:
cli-path-resolution.md (248 lines), visual-variants.md (386 lines).

Every file shares one shape: an H1 title, a "Shared reference for..." opening
paragraph ending in "Apply wherever...", and an optional bold Consumed-by line.

Before/after pairs are rare — only one exists, in scope-contexts.md:75-76. The new
file pairs that shape with AGENTS.md's Before/After format, rather than copying
either wholesale.
```

Checkable: count distinct findings per sentence — before packs four into one sentence; after gives each its own sentence or paragraph.
