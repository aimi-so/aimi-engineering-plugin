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
CONFIRM = PREFIX + "phase-2-confirm-before-asking.md"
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


# --- Confirm before asking (the Phase 2 step that checks research doubts) ---

STATUSES = ("settled", "contradicted", "not-found", "not-checkable", "refused")


def test_confirm_file_states_the_check_and_its_statuses():
    t = text_of(CONFIRM)
    assert "research-oq-check" in t
    assert "research-open-questions.md" in t
    for status in STATUSES:
        assert "`" + status + "`" in t, status
    assert "checked: false" in t
    assert "Not confirmed: tried" in t
    assert "Settled by checking" in t
    for section in SECTIONS:
        assert section in t, section
    assert "AskUserQuestion" not in t
    assert "```" not in t
    # The Not-confirmed line is placed before the Source line.
    assert t.index("Not confirmed: tried") < t.index("`Source:`")
    # The anchor token stays out of what the user reads.
    assert re.search(r"never shows the `OQ<n>` token", t)


def test_confirm_file_defines_the_research_doubts_record():
    t = text_of(CONFIRM)
    assert "## Research Doubts" in t
    assert "`## Open Questions`" in t
    assert t.index("before `## Open Questions`") > t.index("## Research Doubts")
    for suffix in ("[settled: <path>:<line>]", "[resolved: <short English label>]", "[decided: <short English label>]"):
        assert suffix in t, suffix
    assert "- <basename>:OQ<n> <doubt text>" in t
    assert "at least one line" in t
    assert "never counts this section" in t


def test_confirm_file_keeps_agent_mode_to_one_log_line():
    t = text_of(CONFIRM)
    logs = re.findall(r"agent-mode: [^`\n]*", t)
    assert logs == ["agent-mode: research-oq-check settled <S> of <N> research doubts"]
    assert "no settled list is shown" in t


def test_settled_list_precedes_decided_list():
    present = text_of(PRESENT)
    picker = present[present.index("**If `INTERACTIVE_MODE=picker`:**"):present.index("**Agent-mode fallback:**")]
    assert "Settled by checking" in picker
    assert "Decided without asking" in picker
    assert picker.index("Settled by checking") < picker.index("Decided without asking")
    assert "phase-2-confirm-before-asking.md" in picker
    assert "[resolved: <short English label>]" in picker


def test_agent_mode_adds_no_settled_list_token():
    present = text_of(PRESENT)
    start = present.index("**Agent-mode fallback:**")
    end = present.index("### Adaptive Rounds")
    assert "Settled by checking" not in present[start:end]
    assert "Decided without asking" not in present[start:end]


def test_questions_file_adds_the_candidates_before_the_sort():
    t = text_of(QUESTIONS)
    assert "researchDoubtCandidates" in t
    assert t.index("researchDoubtCandidates") < t.index("**Ask or decide.**")


def test_pre_save_writes_the_research_doubts_section():
    t = text_of(PRE_SAVE)
    sections = heading_slices(t, r"^Research Doubts Section$")
    assert len(sections) == 1
    body = sections[0]
    assert "## Research Doubts" in body
    assert "before `## Open Questions`" in body
    assert "phase-2-confirm-before-asking.md" in body
    gate = heading_slices(t, r"Blocking Gate")
    assert len(gate) == 1
    assert "## Research Doubts" in gate[0] and "never counted" in gate[0]
