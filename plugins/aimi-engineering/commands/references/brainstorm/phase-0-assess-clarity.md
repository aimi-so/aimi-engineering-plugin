# Brainstorm: Phase 0: Assess Requirements Clarity

> Loaded by `commands/brainstorm.md` when its `Applies when:` condition holds.

## Phase 0: Assess Requirements Clarity

Decide from the feature description whether brainstorming is needed.

**Clear requirements signals:**
- Specific acceptance criteria provided
- Referenced existing patterns to follow
- Described exact expected behavior
- Constrained, well-defined scope

**If requirements are already clear:**
Use **AskUserQuestion** (picker mode) with this block, an English template translated at run time under the Adaptive Language Rule (`commands/references/user-communication.md`):

```choice
What changes for you: your description already looks detailed enough to plan, so you can go straight to a plan or keep exploring the idea first.
Do you want to run `/aimi:plan` now or keep exploring the idea?
Options:
Plan now (Recommended) — You already gave specific requirements, so more questions would mostly repeat them. If wrong, the plan may miss a detail; you can run a new brainstorm afterwards to refine it.
Keep exploring — I ask more questions and write a brainstorm document before any plan. If wrong, you spend time answering questions you did not need; nothing is lost and you can still plan afterwards.
```

*Agent-mode fallback: if `INTERACTIVE_MODE=agent`, auto-proceed to `/aimi:plan` (the non-disruptive default). Log: `agent-mode: phase-0-plan-redirect auto-proceeded to plan`.*

**If unclear or vague:** proceed to Phase 1.
