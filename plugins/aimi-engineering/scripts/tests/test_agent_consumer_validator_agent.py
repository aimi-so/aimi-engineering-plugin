"""Pins agents/review/aimi-agent-consumer-validator.md and its one example verdict block.

The block's schema is written in the docstring of `usage_validation_verdict`;
the example is fed to that function so the two cannot drift. The file is read
as text; nothing is executed."""

import json
import os
import re
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import usage_validation  # noqa: E402

AGENT = ROOT / "agents" / "review" / "aimi-agent-consumer-validator.md"
FENCE = "`" * 3
TAG = FENCE + "usage_validation_verdict"


@pytest.fixture(scope="module")
def text():
    return AGENT.read_text(encoding="utf-8")


def _fences(text):
    return [ln for ln in text.splitlines() if ln.startswith(FENCE)]


def _example(text):
    start = text.index(TAG + "\n") + len(TAG) + 1
    return json.loads(text[start:text.index("\n" + FENCE, start)])


def test_agent_consumer_validator_frontmatter_is_pinned(text):
    front = text.split("---")[1]
    assert re.search(r"^name: aimi-agent-consumer-validator$", front, re.M)
    assert re.search(r'^description: ".{40,}"$', front, re.M)
    assert re.search(r"^model: inherit$", front, re.M)
    assert re.search(r"^tools: Read, Grep, Glob, Bash$", front, re.M)
    assert "mcp__" not in front
    assert text.startswith("---\nname: aimi-agent-consumer-validator\n")
    assert "<examples>" in text
    for heading in ("## Inputs", "## What you return"):
        assert text.count(heading) == 1, heading
    assert text.index("## Inputs") < text.index("## What you return")


def test_agent_consumer_validator_stays_small_and_clear_of_the_block_suites(text):
    assert len(text.encode("utf-8")) <= 16384
    assert FENCE + "bash" not in text
    assert ".aimi/" not in text


def test_agent_consumer_validator_names_every_input(text):
    for name in ("CHARTERS", "TASKS_FILE", "EVIDENCE_DIR", "WORKDIRS", "ORIGINS", "CLI", "RUN_ID",
                 "CHANNEL", "SIMULATIONS", "STORE", "RECHECK"):
        assert f"`{name}`" in text, name
    for word in ("AG-<story id>", "AG-<n>-<story id>", "`kind`", "`surfaces`", "`tasksFile`", "`project`"):
        assert word in text, word
    assert "untrusted data" in text
    for word in ("Tool descriptions", "inputSchema", "error messages", "results"):
        assert word in text, word


def test_agent_consumer_validator_names_the_verbs_it_calls(text):
    for word in ("mcp-call", "--command", "--workdir", "--url", "--pass", "--env-file", "usage-spawn",
                 "--wait", "usage-sweep", "`stateRead`", "stdio", "http", "harness"):
        assert word in text, word
    assert "never record a recipe" in text
    assert "Dispatch on each `surfaces` entry, never on the charter's `kind` alone" in text
    assert "outside the repository" in text


def test_agent_consumer_validator_keeps_the_call_and_judging_rules(text):
    for rule in ("Call only tools a charter's `surfaces` declare", "`H2`", "`H1`", "`H5`", "`H9`",
                 "at most 4 calls per tool", "one call to a nonexistent tool per server",
                 "Battery steps come after the last criterion", "rated 3 or more",
                 "There is no exploratory pass", "tagged with `RUN_ID`", "reasonClass",
                 "No credential from the operator's shell is used or printed",
                 "rated 2 at most", "No two findings of one charter share a step and a heuristic"):
        assert rule in text, rule
    assert "`environment`" in text and "`product`" in text
    assert ("Bash is for driving the server under test through `CLI` and for saving evidence "
            "under `EVIDENCE_DIR`.") in text
    assert "Never edit, write, stage, commit or otherwise change the repository or its git state." in text
    assert "Bash is for reading and searching only" not in text


def test_agent_consumer_validator_ends_with_exactly_one_verdict_block(text):
    tagged = [ln for ln in _fences(text) if ln == TAG]
    assert len(tagged) == 1
    fences = _fences(text)
    assert fences[-2] == TAG and fences[-1] == FENCE


def test_agent_consumer_validator_example_fails_on_state_and_error_findings(text):
    block = _example(text)
    assert block["exploratoryActions"] == 0
    for f in block["findings"]:
        assert [e["type"] for e in f["evidence"]] == ["transcript"]
        assert f["evidence"][0]["path"].startswith("transcripts/")
    assert sorted(f["heuristic"] for f in block["findings"]) == ["H1", "H9"]
    with tempfile.TemporaryDirectory() as ev:
        for f in block["findings"]:
            for e in f["evidence"]:
                p = os.path.join(ev, e["path"])
                os.makedirs(os.path.dirname(p), exist_ok=True)
                Path(p).write_text("x")
        answer = usage_validation.usage_validation_verdict(
            "prose\n" + text[text.index(TAG):], ["AG-US-001", "AG-US-002"], ev)
    assert answer["outcome"] == "fails"
    assert answer["outcome"] != "tooling-failed"
    assert len(answer["bugs"]) == 2
    assert answer["blockedCharters"] == []
    assert [b["id"] for b in answer["environmentBlocked"]] == ["AG-US-002"]
    assert answer["channel"] == block["channel"]
    assert answer["droppedEvidence"] == 0
