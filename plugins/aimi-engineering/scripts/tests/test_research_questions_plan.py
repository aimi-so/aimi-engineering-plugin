"""Structure-only tests for how /aimi:plan asks about research and spec findings.

The four steps that turn a finding into a question (Phase 0.5, Phase 1.6b, the
Phase 1.8 open-question gate and the Phase 2.5 spec-flow gap gate) sort each
finding by `user-communication.md` § Ask or Decide, show a `Decided without
asking` list, and ask the rest per § Impact-First Choices.

Reads the files only through `plan_text.load_corpus` and asserts tokens,
citations and block structure, never English wording beyond them.
"""

import plan_text

PHASE_0 = "references/plan/phase-0-open-questions-gate.md"
PHASE_1_6 = "references/plan/phase-1-6-research-consolidation.md"
PHASE_1_8 = "references/plan/phase-1-8-open-questions-and-scope-gates.md"
PHASE_2_5 = "references/plan/phase-2-5-spec-flow-gap-gate.md"
STEP_FILES = (PHASE_0, PHASE_1_6, PHASE_1_8, PHASE_2_5)

DECIDED_FORM = "decided: <short English label>"
OLD_HEADER_EXAMPLES = ("OQ · ", "Conflict · ")
AGENT_MODE_LINES = {
    PHASE_1_6: ("agent-mode: phase-1.6b-conflict-gate deferred <N> contradictions",),
    PHASE_1_8: (
        "agent-mode: phase-1.8-oq-gate deferred <N> questions",
        "agent-mode: phase-1.8-scope-pos-gate verified <V> positives; surfaced <S>; deferred <D> decisions",
    ),
    PHASE_2_5: ("agent-mode: phase-2.5-oq-gate deferred <N> questions",),
}
SCOPE_POSITIVE_HEADING = r"Scope-Pruning-Positive Gate"


def _step(path):
    corpus = plan_text.load_corpus()
    assert path in corpus, path
    return corpus[path]


def test_each_step_cites_impact_first_choices_and_ask_or_decide():
    for path in STEP_FILES:
        text = _step(path)
        assert "user-communication.md" in text, path
        assert "Impact-First Choices" in text, path
        assert "Ask or Decide" in text, path


def test_each_step_puts_the_source_on_a_last_line():
    for path in STEP_FILES:
        assert "Source:" in _step(path), path


def test_each_step_shows_the_decided_list():
    for path in STEP_FILES:
        assert "Decided without asking" in _step(path), path


def test_each_step_records_the_decided_label():
    for path in STEP_FILES:
        assert DECIDED_FORM in _step(path), path


def test_brainstorm_write_back_uses_the_decided_suffix():
    text = _step(PHASE_0)
    assert "[" + DECIDED_FORM + "]" in text
    assert "[resolved: <short English label>]" in text


def test_brainstorm_collection_skips_decided_lines():
    text = _step(PHASE_0)
    collection = text.split("Merge both lists", 1)[0]
    assert "[decided:" in collection


def test_no_step_puts_the_anchor_in_the_header():
    for path in STEP_FILES:
        text = _step(path)
        for example in OLD_HEADER_EXAMPLES:
            assert example not in text, (path, example)


def test_agent_mode_lines_are_unchanged():
    for path, lines in AGENT_MODE_LINES.items():
        text = _step(path)
        for line in lines:
            assert line in text, (path, line)


def test_scope_positive_prompt_is_a_choice_block():
    slices = plan_text.heading_slices(_step(PHASE_1_8), SCOPE_POSITIVE_HEADING)
    assert len(slices) == 1
    blocks = [
        body
        for info, body in plan_text.fenced_blocks(slices[0])
        if " ".join(info.split()) == "choice"
    ]
    assert len(blocks) == 1
    lines = blocks[0].split("\n")
    marks = [i for i, line in enumerate(lines) if line.strip() == "Options:"]
    assert len(marks) == 1
    options = [line for line in lines[marks[0] + 1:] if line.strip()]
    assert len(options) == 3
    assert sum(1 for line in options if "(Recommended)" in line) == 1
