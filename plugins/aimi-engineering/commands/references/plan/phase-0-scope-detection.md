# Plan: Phase 0: Implementation Scope Detection

> Loaded by `commands/plan.md` when its `Applies when:` condition holds.

### Implementation Scope Detection

After the brainstorm check, determine the implementation scope:

- **Non-app feature detected** (feature description contains keywords: `refactor`, `rename`, `migrate`, `CLI`, `command-line`, `plugin`, `skill`, `command`, `documentation`, `docs`, `changelog`, `readme` AND does NOT contain app-related signals: `page`, `dashboard`, `form`, `modal`, `UI`, `frontend`, `backend`, `API`) → skip scope question, leave `implementationScope` unset, proceed to Phase 1
- **Backend migration detected** (feature description contains `migrate` or `migration` AND contains backend/server signals: `backend`, `server`, `API`, `database`, `db`, `schema`, `endpoint`, `service` AND does NOT contain frontend/UI signals: `frontend`, `UI`, `page`, `dashboard`, `form`, `modal`, `component`) → skip scope question, leave `implementationScope` unset (legacy single-file mode), proceed to Phase 1
- **Conflicting signals** (both non-app keywords and app-related signals present) → do NOT skip, ask the question below

1. **Auto-detect default from brainstorm context** (if a brainstorm was found):
   - If brainstorm text contains signals like `frontend-only`, `mocked data`, or `prototype` → default to option 1
   - If brainstorm text contains signals like `backend`, `API`, `schema`, or `full-stack` → default to option 2

2. **Ask the user** via AskUserQuestion, as an English template translated at run time, with the two options in this order (option 1 is the frontend prototype, option 2 is full-stack):

```choice
What changes for you: this decides whether the plan builds only the screens with mocked data or the screens and the backend behind them, and so what you review and when it works on real data.
What type of implementation should the plan cover?
Options:
Frontend prototype — Builds the screens with mocked data and no backend, so the review stays small and quick. If wrong, nothing works on real data yet; plan the backend as a separate run afterwards.
Full-stack (Recommended) — Real features need both sides to work, so the plan covers the frontend and the backend together. If wrong, you review backend work you did not need; planning again as a prototype undoes it. [The recommendation follows the default detected from the brainstorm when one was determined; the recommended suffix then moves to that option.]
```

   Present the auto-detected default if one was determined: it is the option carrying the recommended suffix.

3. **Store the result** as `implementationScope: "frontend-only" | "full-stack"` for use in Phase 4 metadata.

### Frontend-Without-Prototype Warning (Advisory)

Runs once, immediately after `implementationScope` is stored above. Purely advisory — it never blocks, aborts, or spawns any Task/agent; the rest of the pipeline continues unchanged regardless of outcome.

**Determine `frontendBearing`:**

- `true` when `implementationScope` is `"frontend-only"` or `"full-stack"`.
- Otherwise, when `ROADMAP_MODE=true`: read `${CLAUDE_PLUGIN_ROOT}/commands/references/ui-signals.md` (the `${CLAUDE_PLUGIN_ROOT}` prefix is required — it is the only form `install.sh` rewrites to `${AIMI_PLUGIN_DIR}` for OpenCode) and apply its Structural Signals section to `SELECTED_PHASE_JSON`'s `creates`, `PHASE_AREAS_JSON` (`areas`), and `PHASE_GOAL` (`goal`) — a match against any of the three sets `frontendBearing = true`.
- Otherwise: `false`.

**Emit the warning.** When `frontendBearing` is `true` AND `resolvedPrototypePaths` is empty, emit exactly one chat line and continue:

```
warning: feature ships a frontend but no prototype exists — run /aimi:brainstorm to create one, or proceed without a visual acceptance target.
```

Otherwise, emit no line.
