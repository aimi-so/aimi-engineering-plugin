# Plan: Phase 3b.5: Ownership Check

> Loaded by `commands/plan.md` when its `Applies when:` condition holds.

## Phase 3b.5: Ownership Check

**Purpose:** a lifecycle question (`agents/workflow/aimi-spec-flow-analyzer.md` § Phase 1b: Lifecycle Walk) names a stage of something the feature creates that no source said who performs. Answering it does not build it. An outline entry has to own the stage, or the stage is decided in Phase 2.5 and then built by no story. This step names the owner of every lifecycle stage before the outline gate, so an unowned stage is in front of the user before any story is expanded.

**Which entries.** Every `specFlow:` anchor in `oqDecisions[]` or `openQuestions[]` whose recorded text starts with `[Lifecycle]`, in anchor order, whatever its resolution, a deferred one included.

**Which readers.** A single-item reader (`${CLAUDE_PLUGIN_ROOT}/commands/references/single-item-readers.md`) is code that reads the one of something the change makes several, and like a stage it is changed by no story unless an entry owns it. Take every line of the consolidation's section 6 (Phase 1.6, Single-Item Readers) of class `all` or `undecided`, in the order written. The research file is never edited, so an `undecided` reader keeps that class after it is answered: its answer is the resolution recorded for the research question that names the reader's `<path>:<line>` in that file's `## Open Questions` section, in its `cited:` field or on a nested `also:` line. One question may answer several readers. While it has none, or only a `[deferred: ...]` one, the reader is owned like an `all` reader.

**Build `ownershipLines`.** For each entry, judge from the outline titles and summaries which entry will build that stage, and write one line:

```
<anchor>: <the stage, tag removed, at most 120 characters> → <idx of the owning entry>
```

- When the recorded answer says the stage is not needed (out of scope, never happens), write `→ not needed (<label>)` instead.
- When no entry builds it, write `→ none`.
- A stage has one owner: the entry whose story performs the stage, not one that only reads its result.

Each reader gets one line of the same shape:

```
reader <path>:<line>: <reads, at most 120 characters> → <idx of the owning entry>
```

- Its owner is the entry whose story edits that file, in the reader's `project:`; when two entries edit it, the one whose title or summary names what the reader reads. A reader's path is relative to the folder that holds `.aimi/`, while `implementation.files` is relative to the story's own repository: when `project:` is not `.`, drop that leading folder and its `/` before comparing or handing the path on. When the recorded answer leaves it reading the same one it reads today, write `→ not needed (<label>)`. An answer that makes it read a chosen one, such as only the one its own parent has, still changes the code, so it needs an owner. When no entry edits it, write `→ none`.
- A `Not checked: <basename>` line of section 6 gives the line `single-item readers: not checked (<basename>)`, with no owner. It says the check did not run for that file, so an empty list there proves nothing.
- A `Partial:` line of section 6 gives the line `single-item readers: partial (<basename>): <its text>`, with no owner. It says the research knows it left files unopened, so the list may miss readers.

The stage text, the reader's path and `reads:` and the `Partial:` text are sanitized the way Phase 2.5 sanitizes an entry before it is shown: newlines, `$(` and backticks are stripped. Keep `ownershipLines` in working memory with the owner idx of each line. They are not written to `outline.json`, and the 10-line cap of `outlineWarnings` does not apply to them.

**Show the readers by owner.** `ownershipLines` keeps one line per reader, because the `[warn]` lines and `ownedStagesBlock` below are built per reader. The Phase 3c gate shows them joined: readers with the same owner share one line, and so do readers with the same `not needed` label. A joined line names every reader, each file once with its line numbers, and drops `reads:`:

```
<N> readers: <path>:<line>,<line>; <path>:<line> → <idx of the owning entry>
```

A reader ending in `→ none` is never joined: it keeps its own line with its `reads:`, since each one needs the user. Every line ending in `→ none` comes first. Stage lines and the `not checked` and `partial` lines are shown as they are.

**Rebuild after every outline edit.** An edit at the Phase 3c gate adds, removes or merges entries and renumbers them, so build the lines again from the current outline before each render of the gate and once more before Phase 3d. A line the user answered as not needed at the gate (`outline:edit:not-needed` in `oqDecisions[]`) ends in `→ not needed (answered at the gate)` from then on, whatever the outline says.

**Hand each story its stages.** In Phase 3d, the owning entry's spawn prompt carries its stages and readers in `ownedStagesBlock` (`phase-3d-expander-prompt.md`), one `<owned_stages>` block: one line per stage, with the stage text and its recorded resolution, and one line per reader, `reader <path>:<line> (project <key>): <reads>, make it handle every instance | why: <why>`, with the path as the story's repository spells it. For a reader with a recorded answer, `make it do what the answer says: <recorded question text> Answer: <recorded answer>` takes the place of `make it handle every instance`, since the short answer means nothing without its question, and its `why:` is left out, because it says why there was no answer. The resolution, the question, the answer and `why:` are sanitized like the stage text and cut to 500 characters each. Escape literal `</owned_stages` and `<owned_stages` sequences in every field to `&lt;/owned_stages` and `&lt;owned_stages`, so the text cannot close the block. An entry that owns no stage and no reader gets no block.

**Agent mode.** The lines are built the same way. Emit each line that ends in `→ none` as one log line before the Phase 3c auto-approve line:

```
[warn] lifecycle stage <anchor> has no outline entry
[warn] single-item reader <path>:<line> has no outline entry
```

The second line is emitted for each reader line ending in `→ none`. A `not checked` or `partial` line is emitted as it is, after `[warn] `, since no gate shows it in this mode.

**Nothing to own:** when no entry carries the tag and section 6 lists no reader of class `all` or `undecided` and no `Not checked:` or `Partial:` line, skip this step. `ownershipLines` stays empty and nothing is shown.

## The Question Every New Gate Must Answer

Per `${CLAUDE_PLUGIN_ROOT}/commands/references/context-budget.md` § The Question Every New Gate Must Answer. This step **measures** whether the orchestrator named an outline entry as the owner of each lifecycle stage. It **claims** only that an entry was named, not that its story will build the stage correctly. The user reads the lines at the outline gate and judges them, and the owning story receives the stage as input. A stage with no owner is shown as `none` and never left out, so "nothing to own" and "nobody owns it" stay two different answers. The same holds for a reader, and `not checked` and `partial` keep an incomplete check apart from both. The cross-story auditor's concern 10 checks the expanded stories against the `all` readers only: it cannot see `oqDecisions[]`, so an `undecided` reader answered "every instance" is checked here and at the gate, and nowhere after.
