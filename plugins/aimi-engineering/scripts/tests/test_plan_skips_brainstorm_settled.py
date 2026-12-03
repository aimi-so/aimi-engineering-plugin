"""Structure-only tests for the Research Doubts skip of Phase 1.8a in /aimi:plan.

When Phase 0 loaded a brainstorm that carries a `## Research Doubts` section,
Phase 1.8a drops every collected research entry whose anchor a recorded line
names, before `research-oq-check` runs, lists it as settled in brainstorm and
records it in `oqDecisions[]`. The plan files are read through
`plan_text.load_corpus`, the brainstorm step file from disk, and the tests
assert tokens, positions and the shared record form, never English wording
beyond them.
"""

import re
from pathlib import Path

import plan_text

PHASE_1_8 = "references/plan/phase-1-8-open-questions-and-scope-gates.md"
PHASE_1_8A = "references/plan/phase-1-8a-confirm-before-asking.md"
BRAINSTORM_STEP = (
    Path(__file__).resolve().parents[2]
    / "commands"
    / "references"
    / "brainstorm"
    / "phase-2-confirm-before-asking.md"
)

HEADING = "Research Doubts"
SUFFIXES = ("settled", "resolved", "decided")
RECORD_FORM = "- <basename>:OQ<n>"
AGENT_MODE_LINE = "agent-mode: phase-1.8a-confirm settled <S> of <N> doubts"


def _file(path):
    corpus = plan_text.load_corpus()
    assert path in corpus, path
    return corpus[path]


def _brainstorm_step():
    return BRAINSTORM_STEP.read_text(encoding="utf-8")


def _step_zero(text):
    """The Step 0 paragraph and its bullets: from its marker to Step 1."""
    start = text.index("**Step 0")
    end = text.index("**Step 1", start)
    return text[start:end]


def _bullet(step, token):
    hits = [b for b in step.split("\n- ") if token in b]
    assert len(hits) == 1, token
    return hits[0]


def test_phase_1_8a_reads_research_doubts_before_the_check():
    text = _file(PHASE_1_8A)
    assert "`## %s`" % HEADING in text
    step = _step_zero(text)
    assert "Phase 0 loaded a brainstorm" in step
    first_check_call = text.index("$AIMI_CLI research-oq-check")
    assert text.index("**Step 0") < first_check_call
    assert text.index("`## %s`" % HEADING) < first_check_call
    assert step.index("Phase 0 loaded a brainstorm") < step.index("`## %s`" % HEADING)
    assert text.index("**Step 0") < text.index("**Step 1")
    blocks = [b for info, b in plan_text.fenced_blocks(step)]
    assert blocks == []


def test_phase_1_8a_matches_the_record_form_exactly():
    step = _step_zero(_file(PHASE_1_8A))
    for suffix in SUFFIXES:
        assert "`[%s: " % suffix in step, suffix
    assert "`<basename>:OQ<n>`" in step
    assert "exactly" in step
    assert "ignored" in step
    assert "more than one line" in step
    assert "never by position" in step
    assert "partially matched" in step


def test_phase_1_8a_sanitizes_recorded_text():
    step = _step_zero(_file(PHASE_1_8A))
    bullet = _bullet(step, "untrusted data")
    for token in ("newlines", "`$(`", "backtick", "500"):
        assert token in bullet, token


def test_skipped_doubts_are_listed_as_settled_in_brainstorm():
    step = _step_zero(_file(PHASE_1_8A))
    bullet = _bullet(step, "`Settled by checking`")
    assert "`Decided without asking`" in bullet
    source = bullet.index("settled in brainstorm")
    assert source < bullet.index("`Settled by checking`")
    assert source < bullet.index("`Decided without asking`")
    assert "`[decided: ...]`" in bullet
    assert "`[resolved: ...]`" in bullet
    assert "`[settled: ...]`" in bullet
    assert "before any question" in bullet


def test_skipped_doubts_are_recorded_by_anchor():
    step = _step_zero(_file(PHASE_1_8A))
    bullet = _bullet(step, "`oqDecisions[]`")
    assert "anchor" in bullet
    assert "researchFile:<basename>:OQ<n>" in bullet
    assert "settled: <short English label>" in bullet
    assert "decided: <short English label>" in bullet
    assert "evidence" in bullet
    assert "2000" in bullet
    assert "…" in bullet
    assert "not re-checked" in bullet
    assert "already resolved by anchor" in bullet
    assert "left untouched" in bullet


def test_agent_mode_adds_no_second_line():
    text = _file(PHASE_1_8A)
    step = _step_zero(text)
    bullet = _bullet(step, "INTERACTIVE_MODE=agent")
    assert "no agent-mode line of its own" in bullet
    assert "no question" in bullet
    assert "agent-mode:" not in step
    assert text.count(AGENT_MODE_LINE) == 1
    assert text.count("agent-mode:") == 1


def test_record_form_agrees_with_the_brainstorm_step():
    brainstorm = _brainstorm_step()
    plan = _file(PHASE_1_8A)
    assert "`## %s`" % HEADING in brainstorm
    assert RECORD_FORM in brainstorm
    assert RECORD_FORM in plan
    brainstorm_lines = [ln for ln in brainstorm.split("\n") if RECORD_FORM in ln]
    plan_lines = [ln for ln in plan.split("\n") if RECORD_FORM in ln]
    assert brainstorm_lines and plan_lines
    shape = re.compile(r"`- <basename>:OQ<n> <doubt text> \[settled: <path>:<line>\]`")
    assert any(shape.search(ln) for ln in brainstorm_lines)
    assert any(shape.search(ln) for ln in plan_lines)
    for suffix in SUFFIXES:
        assert "[%s: " % suffix in brainstorm, suffix
        assert "[%s: " % suffix in plan, suffix
    assert "phase-2-confirm-before-asking.md" in plan
    assert "The Research Doubts record" in plan
    assert "### The Research Doubts record" in brainstorm


def test_phase_1_8_does_not_carry_the_skip():
    assert HEADING not in _file(PHASE_1_8)
