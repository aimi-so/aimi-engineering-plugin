"""The five research agents write their doubts in the shared `## Open Questions` format.

`commands/references/research-open-questions.md` owns the heading, the entry
line and the empty state. Each researcher cites it, names the locked heading,
and does not restate the entry syntax. The doubts each agent used to leave in
free-named prose (the Plan-Then-Search "cannot be answered" lines, the codebase
template's clarification bullet) are routed into the section. The agent files
are read as text.
"""

import re
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[2]
AGENTS = PLUGIN / "agents" / "research"

RESEARCHERS = [
    "aimi-codebase-researcher",
    "aimi-best-practices-researcher",
    "aimi-learnings-researcher",
    "aimi-framework-docs-researcher",
    "aimi-design-bundle-researcher",
]
# The learnings researcher's Plan-Then-Search carries no "cannot be answered"
# rule: its unexamined candidates past the budget are not doubts.
UNANSWERABLE = [r for r in RESEARCHERS if r != "aimi-learnings-researcher"]

REFERENCE = "commands/references/research-open-questions.md"
HEADING = "## Open Questions"
ENTRY_FIELD = " | cited: "


def _text(name):
    return (AGENTS / f"{name}.md").read_text(encoding="utf-8")


def _plan_then_search(text):
    """The Plan-Then-Search block: from its marker to the next `## ` heading."""
    m = re.search(r"Plan-Then-Search:?(?:\*\*)?\n(.*?)(?=\n## )", text, re.DOTALL)
    assert m, "no Plan-Then-Search block"
    return m.group(1)


@pytest.mark.parametrize("name", RESEARCHERS)
def test_every_researcher_cites_the_open_questions_reference(name):
    assert REFERENCE in _text(name)


@pytest.mark.parametrize("name", RESEARCHERS)
def test_every_researcher_names_the_locked_heading(name):
    text = _text(name)
    assert f"`{HEADING}`" in text
    assert "never translated" in text


@pytest.mark.parametrize("name", RESEARCHERS)
def test_no_researcher_restates_the_entry_syntax(name):
    assert ENTRY_FIELD not in _text(name)


@pytest.mark.parametrize("name", UNANSWERABLE)
def test_unanswerable_question_rule_points_at_the_section(name):
    block = _plan_then_search(_text(name))
    rule = next(
        (ln for ln in block.split("\n") if "cannot be answered" in ln), None
    )
    assert rule is not None, "no 'cannot be answered' rule"
    assert f"`{HEADING}`" in rule


def test_codebase_researcher_drops_the_clarification_bullet():
    text = _text("aimi-codebase-researcher")
    assert "Areas needing clarification" not in text
    recs = text.split("### Recommendations", 1)[1].split("```", 1)[0]
    assert HEADING in recs


def test_design_bundle_keeps_the_promote_marker_rule():
    text = _text("aimi-design-bundle-researcher")
    # The template keeps its heading, and the placeholder points at the reference.
    heading_at = text.index(f"\n{HEADING}\n<!--")
    placeholder = text[heading_at : text.index("-->", heading_at)]
    assert REFERENCE in placeholder
    for source in ("contradictions", "missing spec sections", "unanswered chat threads"):
        assert source in placeholder
    # The promotion rule under Coverage Gaps is untouched.
    gaps = text.split("## Spec-Prototype Coverage Gaps", 1)[1].split("## Pitfalls", 1)[0]
    assert "append the marker `[PROMOTE-TO-OPEN-QUESTIONS]`" in gaps
    assert gaps.count("[PROMOTE-TO-OPEN-QUESTIONS]") >= 2
