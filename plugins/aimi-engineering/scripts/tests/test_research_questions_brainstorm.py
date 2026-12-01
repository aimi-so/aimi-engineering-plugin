"""Structure-only tests for how brainstorm asks research-built questions.

Pins the five files under `commands/references/brainstorm/` that compose,
present, resolve and record a question: each cites the two sections of
`user-communication.md` instead of restating them, `phase-2-questions.md`
carries the three new length limits, the `[decided: ...]` record is counted by
the Open Questions gate, and agent mode keeps its log lines.

The text is read only through `brainstorm_text.py`. Asserts structure and
tokens, never English wording.
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from brainstorm_text import heading_slices, load_brainstorm_corpus  # noqa: E402

PREFIX = "references/brainstorm/"
QUESTIONS = PREFIX + "phase-2-questions.md"
PRESENT = PREFIX + "phase-2-present-questions.md"
RESEARCH = PREFIX + "phase-1-research.md"
APPROACH = PREFIX + "phase-3-resolve-approach.md"
PRE_SAVE = PREFIX + "phase-4-pre-save.md"
FILES = [QUESTIONS, PRESENT, RESEARCH, APPROACH, PRE_SAVE]

SECTIONS = ("§ Ask or Decide", "§ Impact-First Choices")


def corpus():
    return load_brainstorm_corpus()


def text_of(key):
    c = corpus()
    assert key in c, key + " is missing from the brainstorm corpus"
    return c[key]


def test_the_five_files_exist():
    c = corpus()
    for key in FILES:
        assert key in c, key


def test_each_file_cites_both_sections_of_user_communication():
    for key in FILES:
        t = text_of(key)
        assert "user-communication.md" in t, key
        for section in SECTIONS:
            assert section in t, (key, section)


def test_questions_file_states_the_three_new_limits():
    t = text_of(QUESTIONS)
    for limit in ("under 30 words", "under 6 words", "under 25 words"):
        assert limit in t, limit


def test_limits_sit_in_rules_and_in_the_approach_format_rule():
    t = text_of(QUESTIONS)
    rules = heading_slices(t, r"^Question Generation Rules$")
    approach = heading_slices(t, r"^Approach Questions$")
    assert len(rules) == 1 and len(approach) == 1
    for body in (rules[0], approach[0]):
        for limit in ("under 30 words", "under 6 words", "under 25 words"):
            assert limit in body, limit


def test_questions_file_drops_the_two_old_limits():
    t = text_of(QUESTIONS)
    assert "under 20 words" not in t
    assert "under 15 words" not in t


def test_questions_file_no_longer_pushes_patterns_into_question_text():
    t = text_of(QUESTIONS)
    assert not re.search(r"reference specific patterns[^\n]*question text", t)
    assert "follow existing pattern" in t


def test_decided_record_token_in_questions_and_present_files():
    assert "[decided:" in text_of(QUESTIONS)
    assert "[decided:" in text_of(PRESENT)


def test_open_questions_gate_counts_decided_as_resolved_and_idempotent():
    gates = heading_slices(text_of(PRE_SAVE), r"Blocking Gate")
    assert len(gates) == 1
    gate = gates[0]
    assert gate.count("[decided:") >= 2  # the counted suffix and the idempotency sentence
    for token in ("[resolved:", "[deferred:"):
        assert token in gate, token
    assert "idempotency" in gate


def test_pre_save_resolve_section_names_decided():
    resolve = heading_slices(text_of(PRE_SAVE), r"^Resolve Open Questions$")
    assert len(resolve) == 1
    assert "[decided:" in resolve[0]


def test_agent_mode_tokens_remain():
    assert "agent-mode: Q<n> auto-selected option A" in text_of(PRESENT)
    assert "agent-mode: phase-3-approach auto-selected option A" in text_of(APPROACH)
    pre_save = text_of(PRE_SAVE)
    assert "agent-mode: phase-4-open-questions deferred <N> questions" in pre_save
    assert "[deferred: agent-mode auto-defer]" in pre_save


def test_agent_mode_adds_no_decided_list_token():
    # The agent-mode paragraph of the present step is the one place the log line lives;
    # it must not mention the decided list.
    present = text_of(PRESENT)
    start = present.index("**Agent-mode fallback:**")
    end = present.index("### Adaptive Rounds")
    assert "[decided:" not in present[start:end]
    assert "Decided without asking" not in present[start:end]
