"""Pins the Run the check again option of the Phase 3d.5 Unresolved Gate.

Reads the gate file straight from the tree and asserts the phrases that carry
each rule, so rewording the gate back to a single option set fails here.
"""

from pathlib import Path

GATE = (
    Path(__file__).resolve().parents[2]
    / "commands" / "references" / "plan" / "phase-3d5-audit-apply-gate.md"
)


def gate_text():
    return GATE.read_text(encoding="utf-8")


def flat(text):
    return " ".join(text.split())


RECOMMENDED = " (Recommended)"


def _labels(block):
    """Labels of the option lines after `Options:`, the recommended suffix stripped."""
    lines = block.splitlines()
    at = [i for i, ln in enumerate(lines) if ln.strip() == "Options:"]
    assert len(at) == 1, "a choice block has exactly one `Options:` line"
    labels = []
    for ln in lines[at[0] + 1:]:
        if not ln.strip():
            continue
        label = ln.split(" — ")[0].strip()
        if label.endswith(RECOMMENDED):
            label = label[: -len(RECOMMENDED)]
        labels.append(label)
    return labels


def choice_blocks():
    """The bodies of the fenced `choice` blocks of the gate, in file order."""
    blocks, cur = [], None
    for ln in gate_text().splitlines():
        stripped = ln.strip()
        if cur is None:
            if stripped.startswith("```") and stripped[3:].strip() == "choice":
                cur = []
        elif stripped.startswith("```"):
            blocks.append("\n".join(cur))
            cur = None
        else:
            cur.append(ln)
    return blocks


def test_stub_gate_offers_four_options_retry_first_apply_absent():
    t = gate_text()
    blocks = choice_blocks()
    assert len(blocks) == 3
    assert _labels(blocks[2]) == ["Run the check again", "Defer as open", "Change the story list", "Abort"]
    assert blocks[2].count("(Recommended)") == 1
    assert "Run the check again (Recommended)" in blocks[2]
    assert "Apply anyway is not offered, because" in flat(t)
    assert "names the attempt number" in flat(t)


def test_falls_back_to_normal_options_after_two_retries():
    t = flat(gate_text())
    assert "After the second retry" in t
    assert "Run the check again is no longer listed" in t
    assert "falls back to the two-question form" in t


def test_trigger_is_audit_failed_status_not_audit_sentinel():
    t = flat(gate_text())
    assert "Only the stub's `status` field, `audit-failed`" in t
    assert "The `_audit` sentinel alone never offers Run the check again" in t
    assert "malformed auditor entry" in t and "patch-cap notice" in t


def test_retry_reenters_at_consolidation_step_without_rewrite_or_reexpansion():
    t = flat(gate_text())
    assert "re-enter the audit at the `consolidation.md` step of `phase-3d5-audit-spawn.md`" in t
    assert "never rewritten" in t
    assert "no story is re-expanded" in t
    assert "The stub stays in place and valid while the retry runs" in t
    assert "on failure this section rewrites the stub" in t
    assert "missing or empty after the consolidation step" in t


def test_edit_outline_resets_attempts_and_rewrites_consolidation():
    t = flat(gate_text())
    assert "resets `auditRetries` to 0 and rewrites `consolidation.md` unconditionally (Run the check again does neither)" in t


def test_agent_mode_retries_once_before_auto_deferral():
    t = flat(gate_text())
    assert "retry the audit once automatically, with one log line per attempt" in t
    assert "a second failure falls through to the auto-deferral below unchanged" in t


def test_defer_paragraph_names_status_only():
    t = flat(gate_text())
    assert "only its `status` of `audit-failed` marks it, never the `_audit` sentinel" in t


def test_option_labels_follow_reader_language():
    assert "reader's language" in gate_text()


def test_two_question_gate_first_question_has_four_options_in_order():
    block = choice_blocks()[0]
    assert _labels(block) == ["Resolve", "Defer as open", "Apply anyway", "Stop here"]
    assert block.count("(Recommended)") == 1
    assert "Resolve (Recommended)" in block


def test_two_question_gate_stop_here_opens_edit_outline_or_abort():
    t = flat(gate_text())
    assert "**Stop here** opens a second question with exactly two options" in t
    assert "`Change the story list`" in t and "`Abort`" in t
    second = choice_blocks()[1]
    assert _labels(second) == ["Change the story list", "Abort"]
    assert second.count("(Recommended)") == 1
    assert "No question in this gate offers more than four options" in t


def test_two_question_gate_stub_set_has_no_resolve_and_label_is_gone():
    t = flat(gate_text())
    assert "Resolve is not offered" in t
    assert "Defer " + "with reason" not in t
