"""Structure tests for commands/references/research-open-questions.md.

The reference fixes the heading, the entry line, the empty state and the
anchor of the section a research file leaves its doubts in. These tests pin
those tokens and parse the reference's own worked example with the stated
rule. `parse_open_questions` is a test-local oracle of the written rule, not a
product function awaiting a caller: the shipped parser is a later story's verb.
"""

import re
from pathlib import Path

REFERENCE = (
    Path(__file__).resolve().parents[2]
    / "commands"
    / "references"
    / "research-open-questions.md"
)
MAX_BYTES = 6144

HEADING = "## Open Questions"
LABELS = (" | cited: ", " | tried: ", " | name: ")
ENTRY_RE = re.compile(r"^[-*] ")
EXAMPLE_RE = re.compile(r"^```markdown\n(.*?)^```", re.DOTALL | re.MULTILINE)


def _reference():
    return REFERENCE.read_text(encoding="utf-8")


def parse_open_questions(text):
    """Return the entries of the `## Open Questions` section of `text`.

    Each entry is a dict with `n` (1-based position among all top-level
    entries), `doubt`, `cited`, `tried` and `name` (None when absent).
    """
    lines = text.split("\n")
    start = next((i for i, ln in enumerate(lines) if ln.startswith(HEADING)), None)
    if start is None:
        return []
    body = []
    for ln in lines[start + 1 :]:
        if ln.startswith("## "):
            break
        body.append(ln)
    if [ln.strip() for ln in body if ln.strip()] == ["None"]:
        return []
    entries = []
    for ln in body:
        if not ENTRY_RE.match(ln):
            continue
        item = ln[2:]
        doubt, sep, rest = item.partition(LABELS[0])
        cited = tried = name = None
        if sep:
            cited_and_more, sep2, after = rest.partition(LABELS[1])
            cited = cited_and_more
            if sep2:
                tried, sep3, name_value = after.partition(LABELS[2])
                name = name_value if sep3 else None
        entries.append(
            {
                "n": len(entries) + 1,
                "doubt": doubt,
                "cited": cited,
                "tried": tried,
                "name": name,
            }
        )
    return entries


def _example():
    match = EXAMPLE_RE.search(_reference())
    assert match, "the reference carries no ```markdown worked example"
    return match.group(1)


def test_reference_states_the_locked_heading():
    text = _reference()
    assert "`## Open Questions`" in text
    assert "grep -c '^## Open Questions'" in text
    assert "`## Verified`" in text
    assert "counts zero" in text
    assert "never translated" in text


def test_reference_states_the_entry_fields():
    text = _reference()
    for label in LABELS:
        assert f"`{label}" in text, label
    assert "` | cited: none`" in text
    assert "`- `" in text and "`* `" in text
    assert "column 0" in text
    assert "never by splitting on every `|`" in text
    assert "The doubt text never contains ` | cited: `" in text
    assert "not entries" in text
    # the four fields appear in the stated order
    order = [text.index(tok) for tok in ("The doubt text.", "cited:", "tried:", "name:")]
    assert order == sorted(order)


def test_reference_states_the_empty_state():
    text = _reference()
    assert "the bare line `None`" in text
    assert "no `## Open Questions` section" in text
    assert "zero entries" in text
    assert parse_open_questions("# Notes\n\n## Open Questions\n\nNone\n") == []
    assert parse_open_questions("# Notes\n\nNothing here.\n") == []
    # a translated heading counts zero, silently
    assert parse_open_questions("## Perguntas em Aberto\n\n- x | cited: none | tried: y\n") == []


def test_reference_states_the_positional_anchor():
    text = _reference()
    assert "`<basename>:OQ<n>`" in text
    assert "1-based position" in text
    assert "`[resolved: ...]`" in text and "`[deferred: ...]`" in text
    assert "never edited after it is written" in text
    assert "`## Verified`" in text
    assert "[PROMOTE-TO-OPEN-QUESTIONS]" in text
    resolved = (
        "## Open Questions\n\n"
        "- a | cited: none | tried: x [resolved: yes]\n"
        "- b | cited: none | tried: y\n"
    )
    assert [e["n"] for e in parse_open_questions(resolved)] == [1, 2]


def test_reference_cites_artifact_language_and_stays_small():
    text = _reference()
    assert "commands/references/user-communication.md" in text
    assert "§ Artifact Language Rule" in text
    assert "AskUserQuestion" not in text
    assert len(text.encode("utf-8")) <= MAX_BYTES


def test_worked_example_parses_to_its_entries():
    entries = parse_open_questions(_example())
    assert [e["n"] for e in entries] == [1, 2, 3]
    for e in entries:
        assert e["cited"] is not None and e["tried"] is not None
    first, second, third = entries
    # a pipe inside tried: stays whole, and the name field is split off after it
    assert first["tried"] == 'grep -rn "withRetry" src | head -5'
    assert first["name"] == "withRetry"
    assert first["cited"] == "src/queue/retry.ts:41"
    assert second["cited"] == "none"
    assert second["name"] is None
    assert third["name"] is None
    # nested and continuation lines are not entries and not part of any value
    doubts = [e["doubt"] for e in entries]
    assert not any("second search" in d for d in doubts)
    assert not any("commented out" in e["tried"] for e in entries)
    assert len(entries) == sum(1 for ln in _example().split("\n") if ENTRY_RE.match(ln))
    # the example carries each shape the criteria name
    lines = _example().split("\n")
    assert any(ln.startswith("  - ") for ln in lines), "no nested line"
    assert any(
        ln.startswith("  ") and ln.strip() and not ln.lstrip().startswith(("- ", "* "))
        for ln in lines
    ), "no continuation line"
    assert re.search(r"\| tried: [^|]*\|", lines[2]), "no tried value holding a pipe"
