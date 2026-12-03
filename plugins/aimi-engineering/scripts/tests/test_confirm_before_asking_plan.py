"""Structure-only tests for Phase 1.8a, the confirm-before-asking step of /aimi:plan.

Between collecting a researcher entry and sorting it (Phase 1.8), the new step
runs `research-oq-check` once per research file, settles what the cited file
settles, shows a `Settled by checking` list and records each settled entry in
`oqDecisions[]`. Reads the files only through `plan_text.load_corpus` and
asserts tokens, positions and citations, never English wording beyond them.
"""

import re

import plan_text

ROUTER = "plan.md"
PHASE_1_8 = "references/plan/phase-1-8-open-questions-and-scope-gates.md"
PHASE_1_8A = "references/plan/phase-1-8a-confirm-before-asking.md"
SCHEMA = "references/plan/phase-4-schema-v33.md"
BASENAME = "phase-1-8a-confirm-before-asking.md"

STATUSES = ("settled", "contradicted", "not-found", "refused", "not-checkable")
AGENT_MODE_LINE = "agent-mode: phase-1.8a-confirm settled <S> of <N> doubts"


def _file(path):
    corpus = plan_text.load_corpus()
    assert path in corpus, path
    return corpus[path]


def _router_entry():
    text = _file(ROUTER)
    slices = plan_text.heading_slices(text, r"^Phase 1\.8a\b")
    assert len(slices) == 1
    return slices[0]


def test_router_entry_reaches_phase_1_8a():
    entry = _router_entry()
    assert re.search(r"Read .*references/plan/%s in full" % re.escape(BASENAME), entry)
    lines = [line for line in entry.split("\n") if line.startswith("Applies when:")]
    assert len(lines) == 1
    assert "researcher entry" in lines[0]
    assert "skip" in lines[0]
    router = _file(ROUTER)
    assert router.index("## Phase 1.8a") > router.index("## Phase 1.8:")
    assert router.index("## Phase 1.8a") < router.index("## Phase 1.9:")


def test_phase_1_8_pointer_sits_between_sanitize_and_sort():
    text = _file(PHASE_1_8)
    assert text.count(BASENAME) == 1
    pointer = text.index(BASENAME)
    assert text.index("**Sanitize OQ text**") < pointer
    assert pointer < text.index("**Sort before the cap.**")


def test_phase_1_8a_calls_the_check_and_names_every_status():
    text = _file(PHASE_1_8A)
    assert "research-oq-check" in text
    assert "metadata.researchPaths" in text
    assert "reusedResearch" in text
    assert "anchor" in text
    for status in STATUSES:
        assert "`%s`" % status in text, status
    blocks = [b for info, b in plan_text.fenced_blocks(text) if info == "bash"]
    assert len(blocks) == 1
    assert "research-oq-check" in blocks[0]
    assert "AIMI_CLI" in blocks[0]


def test_phase_1_8a_settle_exclusions_and_fallbacks():
    text = _file(PHASE_1_8A)
    assert "Only `settled` resolves an entry" in text
    assert "checked: false" in text
    assert "could not be checked" in text
    assert "tried" in text
    assert "always-asked" in text
    assert "Ask or Decide" in text
    assert "add or remove plan work" in text
    assert "Scope-Pruning" in text


def test_phase_1_8a_lists_and_records_settled_entries():
    text = _file(PHASE_1_8A)
    assert "Settled by checking" in text
    assert "Decided without asking" in text
    assert text.index("Settled by checking") < text.index("Decided without asking")
    assert "outside the cap" in text
    assert "oqDecisions[]" in text
    assert "settled: <short English label>" in text
    assert "researchFile:<basename>:OQ<n>" in text
    assert "2000" in text
    assert "…" in text


def test_phase_1_8a_agent_mode_line():
    text = _file(PHASE_1_8A)
    assert text.count(AGENT_MODE_LINE) == 1
    blocks = [b for info, b in plan_text.fenced_blocks(text) if b.strip() == AGENT_MODE_LINE]
    assert len(blocks) == 1


def test_phase_1_8a_cites_its_rules_and_asks_nothing():
    text = _file(PHASE_1_8A)
    assert "research-open-questions.md" in text
    assert "context-budget.md" in text
    assert "The Question Every New Gate Must Answer" in text
    assert "user-communication.md" in text
    assert "AskUserQuestion" not in text


def test_schema_allows_evidence_on_settled_entries():
    text = _file(SCHEMA)
    lines = [line for line in text.split("\n") if line.lstrip().startswith('"evidence"')]
    assert len(lines) == 1
    line = lines[0]
    assert "codebaseVerified" in line
    assert "researchFile:<basename>:OQ<n>" in line
    assert "settled:" in line
    assert "2000" in line
