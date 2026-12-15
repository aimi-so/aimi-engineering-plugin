# Plan: Phase 3b.5: Ownership Check

> Loaded by `commands/plan.md` when its `Applies when:` condition holds.

## Phase 3b.5: Ownership Check

**Purpose:** a lifecycle question (`agents/workflow/aimi-spec-flow-analyzer.md` § Phase 1b: Lifecycle Walk) names a stage of something the feature creates that no source said who performs. Answering it does not build it. An outline entry has to own the stage, or the stage is decided in Phase 2.5 and then built by no story. This step names the owner of every lifecycle stage before the outline gate, so an unowned stage is in front of the user before any story is expanded.

**Which entries.** Every `specFlow:` anchor in `oqDecisions[]` or `openQuestions[]` whose recorded text starts with `[Lifecycle]`, in anchor order, whatever its resolution, a deferred one included.

**Build `ownershipLines`.** For each entry, judge from the outline titles and summaries which entry will build that stage, and write one line:

```
<anchor>: <the stage, tag removed, at most 120 characters> → <idx of the owning entry>
```

- When the recorded answer says the stage is not needed (out of scope, never happens), write `→ not needed (<label>)` instead.
- When no entry builds it, write `→ none`.
- A stage has one owner: the entry whose story performs the stage, not one that only reads its result.

The stage text is sanitized the way Phase 2.5 sanitizes an entry before it is shown: newlines, `$(` and backticks are stripped. Keep `ownershipLines` in working memory with the owner idx of each line. They are not written to `outline.json`, and the 10-line cap of `outlineWarnings` does not apply to them.

**Rebuild after every outline edit.** An edit at the Phase 3c gate adds, removes or merges entries and renumbers them, so build the lines again from the current outline before each render of the gate and once more before Phase 3d.

**Hand each story its stages.** In Phase 3d, the owning entry's spawn prompt carries its stages in `ownedStagesBlock` (`phase-3d-expander-prompt.md`): one line per stage, with the stage text and its recorded resolution, the resolution sanitized like the stage text and cut to 500 characters. Escape literal `</owned_stages` and `<owned_stages` sequences in both to `&lt;/owned_stages` and `&lt;owned_stages`, so the text cannot close the block. An entry that owns no stage gets no block.

**Agent mode.** The lines are built the same way. Emit each line that ends in `→ none` as one log line before the Phase 3c auto-approve line:

```
[warn] lifecycle stage <anchor> has no outline entry
```

**Nothing to own:** when no entry carries the tag, skip this step. `ownershipLines` stays empty and nothing is shown.

## The Question Every New Gate Must Answer

Per `${CLAUDE_PLUGIN_ROOT}/commands/references/context-budget.md` § The Question Every New Gate Must Answer. This step **measures** whether the orchestrator named an outline entry as the owner of each lifecycle stage. It **claims** only that an entry was named, not that its story will build the stage correctly. The user reads the lines at the outline gate and judges them, and the owning story receives the stage as input. A stage with no owner is shown as `none` and never left out, so "nothing to own" and "nobody owns it" stay two different answers.
