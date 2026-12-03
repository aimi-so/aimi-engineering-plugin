"""Structure-only tests for how the Phase 1.8 gate of /aimi:plan collects and asks.

After US-004 the gate settles what a read can settle (Phase 1.8a). This module
pins what stays in the gate itself: collection through the fixed research
format, text dedup, the cap order, the reused-files note, and the wording of
the questions left to ask. Reads the file only through `plan_text.load_corpus`
and asserts tokens and positions, never English wording beyond them.
"""

import plan_text

PHASE_1_8 = "references/plan/phase-1-8-open-questions-and-scope-gates.md"
NEGATIVE_HEADING = "### Phase 1.8 Scope-Pruning-Negative Gate"
POINTER = "phase-1-8a-confirm-before-asking.md"


def _gate():
    corpus = plan_text.load_corpus()
    assert PHASE_1_8 in corpus, PHASE_1_8
    text = corpus[PHASE_1_8]
    assert text.count(NEGATIVE_HEADING) == 1
    return text.split(NEGATIVE_HEADING, 1)[0]


def _bullet(text, start):
    lines = [line for line in text.split("\n") if line.startswith(start)]
    assert len(lines) == 1, start
    return lines[0]


def test_collection_reads_top_level_entries_per_the_fixed_format():
    gate = _gate()
    assert "research-open-questions.md" in gate
    item = _bullet(gate, "1. **Researcher `## Open Questions` sections.**")
    assert "research-open-questions.md" in item
    assert "top-level" in item
    assert "`None`" in item
    assert "<basename>:OQ<n>" in item
    assert "[PROMOTE-TO-OPEN-QUESTIONS]" in _bullet(gate, "2. ")


def test_text_dedup_keeps_the_first_anchor_before_the_check():
    gate = _gate()
    assert gate.count("case and whitespace") == 1
    dedup = gate.index("case and whitespace")
    assert gate.index("**Dedup by anchor:**") < dedup
    assert dedup < gate.index(POINTER)
    paragraph = _bullet(gate, "**Dedup by text:**")
    assert "first anchor" in paragraph
    assert "never asked" in paragraph


def test_cap_ranks_framework_docs_after_best_practices():
    cap = _bullet(_gate(), "**20-OQ aggregate cap")
    order = ["codebase", "best-practices", "framework-docs", "learnings", "design-bundle"]
    positions = [cap.index(name) for name in order]
    assert positions == sorted(positions)


def test_note_counts_reused_files_without_the_section():
    gate = _gate()
    note = _bullet(gate, "**Reused files note.**")
    assert "reusedResearch" in note
    assert "<K> reused research files" in note
    assert "None" in note
    assert "agent mode" in note
    assert gate.index("<K> reused research files") < gate.index("Merge all collected entries")


def test_remaining_questions_say_unconfirmed_and_what_was_tried():
    gate = _gate()
    bullet = _bullet(gate, "- Call AskUserQuestion for every remaining entry")
    assert "Not confirmed: tried <what was tried>" in bullet
    assert "found at <path:line>" in bullet
    assert "could not be checked" in bullet
    for status in ("contradicted", "not-found", "not-checkable", "refused"):
        assert "`%s`" % status in bullet, status
    assert bullet.index("Not confirmed") < bullet.index("Source:")
    assert "Impact-First Choices" in bullet
    assert bullet.count("AskUserQuestion") == 1
