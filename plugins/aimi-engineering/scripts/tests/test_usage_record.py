"""Tests for scripts/usage_record.py, the one copy of the usage-validation record
rule both writers share: roadmap.py's record-usage-validation (a phase) and
tasks.py's usage-validation-record (a flat run).

The module is exercised directly here; the two writers' CLI-level behaviour is
pinned in test_roadmap.py and test_tasks.py.
"""

import ast
import json
import os
import re
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import usage_record as U  # noqa: E402

P = "Error: some-verb: "


def _refusal(capsys, fn, *args):
    with pytest.raises(SystemExit) as exc:
        fn(*args)
    assert exc.value.code == 1
    return capsys.readouterr().err


def test_vocabulary_and_caps():
    assert U.STATUSES == ("passed", "failing", "skipped")
    assert U.KINDS == ("not-applicable", "unable-to-evaluate", "disabled-by-operator")
    assert U.FINDING_STATUSES == ("open", "fixed", "accepted")
    assert (U.REASON_MAXLEN, U.FINDING_REASON_MAXLEN, U.FINDINGS_MAX) == (2000, 500, 200)
    assert U.FINDING_KEY.match("CH-US-001:2:H1") and not U.FINDING_KEY.match("-bad")


@pytest.mark.parametrize("argv,message", [
    ([], "--status must be one of passed|failing|skipped, got: "),
    (["--status", "nope"], "--status must be one of passed|failing|skipped, got: nope"),
    (["--status", "passed", "--kind", "not-applicable"], "--kind is only allowed with --status skipped"),
    (["--status", "skipped"], "--kind is required with --status skipped"),
    (["--status", "skipped", "--kind", "bad", "--reason", "r"],
     "--kind must be one of not-applicable|unable-to-evaluate|disabled-by-operator, got: bad"),
    (["--status", "failing"], "--reason is required with --status failing"),
    (["--status", "skipped", "--kind", "not-applicable", "--reason", "  "], "--reason is required with --status skipped"),
    (["--status", "passed", "--rounds", "x"], "--rounds must be a non-negative integer, got: x"),
    (["--status", "passed", "--rounds"], "--rounds must be a non-negative integer, got: "),
    (["--status", "passed", "--findings-json", "{bad"], "--findings-json is not valid JSON"),
    (["--status", "passed", "--findings-json", "[]"], "--findings-json must be a JSON object"),
    (["--status", "passed", "--findings-json", '{"-bad":{"status":"open"}}'], "--findings-json key is not allowed: -bad"),
    (["--status", "passed", "--findings-json", '{"k":{"status":"x"}}'],
     "--findings-json entry 'k' needs a status of open|fixed|accepted"),
    (["--status", "passed", "--findings-json", '{"k":{"status":"open","reason":3}}'],
     "--findings-json reason of 'k' must be a string"),
    (["--status", "passed", "--findings-json", '{"k":{"status":"accepted"}}'],
     "--findings-json entry 'k' is accepted and needs a reason"),
])
def test_parse_request_refusals_carry_the_callers_prefix(capsys, argv, message):
    assert _refusal(capsys, U.parse_request, argv, P) == P + message + "\n"


def test_parse_request_defaults_and_sanitizing():
    req = U.parse_request(["--status", "passed"], P)
    assert req == {"status": "passed", "kind": None, "reason": "", "review": None, "rounds": 0, "findings": {}}
    req = U.parse_request(["--status", "failing", "--reason", "a" * 3000, "--rounds", "2", "--review", "r.md"], P)
    assert len(req["reason"]) <= U.REASON_MAXLEN and req["rounds"] == 2 and req["review"] == "r.md"


def test_build_record_shape_and_key_order():
    _, rec = U.build_record(U.parse_request(["--status", "passed"], P), None)
    assert list(rec) == ["status", "rounds", "recordedAt"]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", rec["recordedAt"])
    req = U.parse_request(["--status", "skipped", "--kind", "not-applicable", "--reason", "no ui",
                           "--review", "r.md", "--rounds", "1",
                           "--findings-json", '{"a:1:H1":{"status":"open"}}'], P)
    _, rec = U.build_record(req, None)
    assert list(rec) == ["status", "kind", "reason", "review", "rounds", "findings", "recordedAt"]


def test_build_record_carries_only_unrestated_accepted_findings_and_caps():
    previous = {"status": "failing", "reason": "r", "findings": {
        "a": {"status": "accepted", "reason": "known"}, "b": {"status": "open"}, "c": {"status": "fixed"}}}
    req = U.parse_request(["--status", "passed", "--findings-json", '{"d":{"status":"open"}}'], P)
    assert list(U.build_record(req, previous)[1]["findings"]) == ["d", "a"]
    restated = U.parse_request(["--status", "passed", "--findings-json", '{"a":{"status":"fixed"}}'], P)
    assert U.build_record(restated, previous)[1]["findings"] == {"a": {"status": "fixed"}}
    many = json.dumps({"k%d" % i: {"status": "open"} for i in range(250)})
    assert len(U.build_record(U.parse_request(["--status", "passed", "--findings-json", many], P), None)[1]["findings"]) == 200


def test_build_record_tolerates_malformed_previous_records():
    req = U.parse_request(["--status", "passed"], P)
    for previous in ("x", [], {"findings": "x"}, {"findings": {"a": "x"}}):
        assert "findings" not in U.build_record(req, previous)[1]


def test_module_imports_only_the_standard_library_and_sanitize():
    tree = ast.parse((SCRIPTS / "usage_record.py").read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add(node.module.split(".")[0])
    assert names <= {"json", "re", "sys", "time", "sanitize"}, names


@pytest.mark.parametrize("module", ["roadmap.py", "tasks.py"])
def test_neither_writer_keeps_a_copy_of_the_rule(module):
    text = (SCRIPTS / module).read_text(encoding="utf-8")
    assert "USAGE_VALIDATION_" not in text
    assert "def _usage_validation_findings" not in text
    assert "usage_record.parse_request(" in text and "usage_record.build_record(" in text


FAILING = {"status": "failing", "reason": "open bug", "rounds": 1, "findings": {"a": {"status": "accepted", "reason": "k"}}}


def test_an_unable_to_evaluate_skip_keeps_a_stored_failing_record():
    req = U.parse_request(["--status", "skipped", "--kind", "unable-to-evaluate", "--reason", "env down"], P)
    assert U.build_record(req, FAILING) == ("keep", FAILING)
    assert U.kept_answer(FAILING, req) == {
        "kept": "failing",
        "requested": {"status": "skipped", "kind": "unable-to-evaluate", "reason": "env down"},
        "usageValidation": FAILING,
    }


@pytest.mark.parametrize("argv", [
    ["--status", "passed"],
    ["--status", "failing", "--reason", "new"],
    ["--status", "skipped", "--kind", "disabled-by-operator", "--reason", "decided"],
    ["--status", "skipped", "--kind", "not-applicable", "--reason", "nothing to use"],
])
def test_a_judged_or_chosen_verdict_overwrites_a_stored_failing_record(argv):
    action, rec = U.build_record(U.parse_request(argv, P), FAILING)
    assert action == "write" and rec["status"] == argv[1]
    assert rec["findings"]["a"]["status"] == "accepted"


@pytest.mark.parametrize("previous", [None, {"status": "passed"}, {"status": "skipped", "kind": "not-applicable"}, "x"])
def test_an_unable_to_evaluate_skip_overwrites_anything_but_failing(previous):
    req = U.parse_request(["--status", "skipped", "--kind", "unable-to-evaluate", "--reason", "env down"], P)
    action, rec = U.build_record(req, previous)
    assert action == "write" and rec["kind"] == "unable-to-evaluate"


# ---------------------------------------------------------------------------
# one part per validator
# ---------------------------------------------------------------------------

SKIP_NA = ["--kind", "not-applicable", "--reason", "no agent surface"]


def _part(validator, status, *extra, previous=None):
    argv = ["--validator", validator, "--status", status, *extra]
    if status == "skipped" and "--kind" not in extra:
        argv += SKIP_NA
    action, record = U.build_record(U.parse_request(argv, P), previous)
    assert action == "write"
    return record


@pytest.mark.parametrize("argv", [["--validator", "ux"], ["--validator", ""], ["--validator"]])
def test_validator_part_refuses_a_bad_value(capsys, argv):
    got = argv[1] if len(argv) > 1 else ""
    assert _refusal(capsys, U.parse_request, ["--status", "passed"] + argv, P) == (
        P + "--validator must be one of usage|agent-consumer, got: " + got + "\n")


def test_validator_part_writes_in_either_order():
    a = _part("usage", "passed")
    ab = _part("agent-consumer", "skipped", previous=a)
    assert ab["status"] == "passed" and "kind" not in ab and "reason" not in ab
    assert ab["validators"]["usage"]["status"] == "passed"
    assert ab["validators"]["agent-consumer"] == {
        "status": "skipped", "kind": "not-applicable", "reason": "no agent surface", "rounds": 0}
    b = _part("agent-consumer", "skipped")
    assert b["status"] == "skipped" and b["kind"] == "not-applicable"
    ba = _part("usage", "passed", previous=b)
    assert ba["status"] == "passed" and set(ba["validators"]) == {"usage", "agent-consumer"}
    assert list(ab) == ["status", "rounds", "validators", "recordedAt"]


def test_validator_part_legacy_failing_record_stays_failing():
    legacy = {"status": "failing", "reason": "login broken", "rounds": 2}
    rec = _part("agent-consumer", "passed", previous=legacy)
    assert rec["status"] == "failing" and rec["reason"] == "usage: login broken" and rec["rounds"] == 2
    assert rec["validators"]["usage"] == {"status": "failing", "reason": "login broken", "rounds": 2}
    assert rec["validators"]["agent-consumer"]["status"] == "passed"


def test_validator_part_keeps_a_failing_part():
    stored = _part("agent-consumer", "failing", "--reason", "tool lies")
    req = U.parse_request(["--validator", "agent-consumer", "--status", "skipped",
                           "--kind", "unable-to-evaluate", "--reason", "env down"], P)
    assert U.build_record(req, stored) == ("keep", stored)
    assert U.kept_answer(stored, req) == {
        "kept": "failing",
        "requested": {"status": "skipped", "kind": "unable-to-evaluate", "reason": "env down",
                      "validator": "agent-consumer"},
        "usageValidation": stored,
    }
    # The other validator's failing part is not this part: nothing is kept.
    other = U.parse_request(["--validator", "usage", "--status", "skipped",
                             "--kind", "unable-to-evaluate", "--reason", "env down"], P)
    action, rec = U.build_record(other, stored)
    assert action == "write" and rec["status"] == "failing"
    # A legacy failing record is the usage part.
    legacy = {"status": "failing", "reason": "r", "rounds": 0}
    assert U.build_record(other, legacy)[0] == "keep"
    assert U.build_record(U.parse_request(["--validator", "agent-consumer", "--status", "skipped",
                                           "--kind", "unable-to-evaluate", "--reason", "x"], P), legacy)[0] == "write"


@pytest.mark.parametrize("usage_kind,agent_kind,expected", [
    ("unable-to-evaluate", "disabled-by-operator", "unable-to-evaluate"),
    ("unable-to-evaluate", "not-applicable", "unable-to-evaluate"),
    ("disabled-by-operator", "not-applicable", "disabled-by-operator"),
    ("not-applicable", "disabled-by-operator", "disabled-by-operator"),
    ("not-applicable", "not-applicable", "not-applicable"),
])
def test_validator_part_skip_kind_strength_and_joined_reason(usage_kind, agent_kind, expected):
    first = _part("usage", "skipped", "--kind", usage_kind, "--reason", "u-why")
    rec = _part("agent-consumer", "skipped", "--kind", agent_kind, "--reason", "a-why", previous=first)
    assert rec["status"] == "skipped" and rec["kind"] == expected
    carrying = [n for n, k in (("usage", usage_kind), ("agent-consumer", agent_kind)) if k == expected]
    reasons = {"usage": "u-why", "agent-consumer": "a-why"}
    assert rec["reason"] == "; ".join(n + ": " + reasons[n] for n in carrying)
    long_first = _part("usage", "skipped", "--kind", "not-applicable", "--reason", "x" * 1990)
    capped = _part("agent-consumer", "skipped", "--kind", "not-applicable", "--reason", "y" * 1990, previous=long_first)
    assert len(capped["reason"]) == U.REASON_MAXLEN


def test_validator_part_recomputes_rounds_review_and_recorded_at():
    first = _part("usage", "passed", "--rounds", "3", "--review", "usage.md")
    first["recordedAt"] = "2000-01-01T00:00:00Z"
    second = _part("agent-consumer", "passed", "--rounds", "1", previous=first)
    assert second["rounds"] == 3 and second["review"] == "usage.md"
    assert second["recordedAt"] != "2000-01-01T00:00:00Z"
    assert second["validators"]["agent-consumer"] == {"status": "passed", "rounds": 1}
    third = _part("agent-consumer", "passed", "--rounds", "5", "--review", "agent.md", previous=second)
    assert third["rounds"] == 5 and third["review"] == "agent.md"


def test_validator_part_findings_merge_and_cap():
    previous = {"status": "failing", "reason": "r", "rounds": 0, "findings": {
        "CH-1": {"status": "open"}, "CH-2": {"status": "accepted", "reason": "known"},
        "AG-1": {"status": "open"}, "AG-2": {"status": "fixed"}, "X-1": {"status": "open"}}}
    rec = _part("usage", "failing", "--reason", "again", "--findings-json", '{"CH-9":{"status":"open"}}',
                previous=previous)
    assert list(rec["findings"]) == ["CH-9", "CH-2", "AG-1", "AG-2", "X-1"]
    rec = _part("agent-consumer", "failing", "--reason", "again", "--findings-json", '{"AG-9":{"status":"open"}}',
                previous=previous)
    assert list(rec["findings"]) == ["AG-9", "CH-1", "CH-2", "X-1"]
    many = json.dumps({"CH-%d" % i: {"status": "open"} for i in range(250)})
    capped = _part("usage", "passed", "--findings-json", many, previous=previous)
    assert len(capped["findings"]) == U.FINDINGS_MAX


def test_validator_part_flagless_write_replaces_the_parts():
    both = _part("agent-consumer", "failing", "--reason", "bad", previous=_part("usage", "passed"))
    assert "validators" in both
    action, rec = U.build_record(U.parse_request(["--status", "passed"], P), both)
    assert action == "write" and "validators" not in rec
    assert list(rec) == ["status", "rounds", "recordedAt"]
