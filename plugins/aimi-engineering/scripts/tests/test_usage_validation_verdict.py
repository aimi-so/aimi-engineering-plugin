"""Tests for `usage-validation-verdict` and usage_validation.usage_validation_verdict.

Every case drives the verb through aimi-cli.sh against a throwaway root outside
the repository, with the validator's message on stdin."""

import json
import os
import subprocess
import sys
import tempfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
sys.path.insert(0, SCRIPTS)

CLI = os.path.join(SCRIPTS, "aimi-cli.sh")
FENCE = "`" * 3


@pytest.fixture
def root():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = os.path.realpath(tmp)
        os.makedirs(os.path.join(tmp, ".aimi"))
        os.makedirs(os.path.join(tmp, "ev"))
        with open(os.path.join(tmp, "ev", "shot.png"), "w") as fh:
            fh.write("x")
        with open(os.path.join(tmp, "req.json"), "w") as fh:
            json.dump({"charters": [{"id": "CH-US-001"}, {"id": "CH-US-002"}]}, fh)
        yield tmp


def run(root, message, *extra, required="req.json", evidence="ev"):
    return subprocess.run(["bash", CLI, "usage-validation-verdict", "--required-file", required,
                           "--evidence-dir", evidence, *extra],
                          cwd=root, input=message, capture_output=True, text=True)


def answer(root, message, *extra):
    r = run(root, message, *extra)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def block(obj, tag="usage_validation_verdict"):
    return "done\n" + FENCE + tag + "\n" + (obj if isinstance(obj, str) else json.dumps(obj)) + "\n" + FENCE + "\n"


def charters(*ids, status="executed"):
    return [{"id": i, "status": status, "reason": "r" if status == "blocked" else ""} for i in ids]


def finding(cid="CH-US-001", step=1, heuristic="H1", kind="bug", severity=3, evidence=None, **kw):
    f = {"charterId": cid, "step": step, "heuristic": heuristic, "kind": kind, "severity": severity,
         "frequency": 2, "impact": 2, "persistence": 2, "title": "T", "expected": "E", "observed": "O",
         "evidence": [{"type": "screenshot", "path": "shot.png"}] if evidence is None else evidence}
    f.update(kw)
    return f


def good(**kw):
    b = {"charters": charters("CH-US-001", "CH-US-002"), "findings": [], "origins": ["http://localhost:3000"],
         "exploratoryActions": 4, "summary": "fine"}
    b.update(kw)
    return b


def test_usage_validation_verdict_pass(root):
    a = answer(root, block(good(verdict="fails")))
    assert a["outcome"] == "pass"
    assert a["counts"] == {"planned": 2, "executed": 2, "blocked": 0, "exploratoryActions": 4}
    assert a["bugs"] == [] and a["decisions"] == [] and a["unmapped"] == []


def test_usage_validation_verdict_only_last_block_is_read(root):
    msg = block(good()) + block(good(origins=["https://example.com"]))
    assert answer(root, msg)["outcome"] == "tooling-failed"
    msg = block(good()) + FENCE + "usage_validation_verdict\n" + json.dumps(good()) + "\n"
    a = answer(root, msg)
    assert a["outcome"] == "tooling-failed" and "closing fence" in a["reason"]
    assert answer(root, "")["outcome"] == "tooling-failed"
    assert answer(root, "no block here")["outcome"] == "tooling-failed"
    assert answer(root, block("{nope"))["outcome"] == "tooling-failed"
    assert answer(root, block("[1]"))["outcome"] == "tooling-failed"
    assert answer(root, block(good()).replace(FENCE + "usage", FENCE + " usage"))["outcome"] == "tooling-failed"


@pytest.mark.parametrize("mutate,name", [
    (lambda b: b.pop("origins"), "origins"),
    (lambda b: b.update(exploratoryActions="4"), "exploratoryActions"),
    (lambda b: b.update(charters=charters("CH-US-001") + charters("CH-US-001")), "id"),
    (lambda b: b.update(charters=[{"id": "CH-US-001", "status": "maybe"}]), "status"),
    (lambda b: b.update(charters=[{"id": "CH-US-001", "status": "blocked"}]), "reason"),
    (lambda b: b.update(findings=[finding(cid="CH-X")]), "charterId"),
    (lambda b: b.update(findings=[finding(step=0)]), "step"),
    (lambda b: b.update(findings=[finding(heuristic="H11")]), "heuristic"),
    (lambda b: b.update(findings=[finding(severity=5)]), "severity"),
    (lambda b: b.update(findings=[finding(kind="nit")]), "kind"),
    (lambda b: b.update(findings=[finding(), finding()]), "repeats"),
    (lambda b: b.update(findings=[finding(evidence=[{"type": "screenshot", "path": "shot.png"}] * 11)]), "evidence"),
    (lambda b: b.update(charters=[{"id": "C%d" % i, "status": "executed"} for i in range(101)]), "charters"),
    (lambda b: b.update(findings=[finding(step=i + 1) for i in range(201)]), "findings"),
])
def test_usage_validation_verdict_schema_names_the_field(root, mutate, name):
    b = good()
    mutate(b)
    a = answer(root, block(b))
    assert a["outcome"] == "tooling-failed" and name in a["reason"]


def test_usage_validation_verdict_evidence_and_cap(root):
    os.makedirs(os.path.join(root, "outside"))
    open(os.path.join(root, "outside", "f.png"), "w").close()
    os.symlink(os.path.join(root, "outside"), os.path.join(root, "ev", "lnk"))
    os.symlink(os.path.join(root, "ev", "shot.png"), os.path.join(root, "ev", "self.png"))
    bad = [{"type": "screenshot", "path": p} for p in
           ["../outside/f.png", "/etc/passwd", "lnk/f.png", "self.png", "missing.png", "."]]
    bad.append({"type": "command", "path": "shot.png"})
    a = answer(root, block(good(findings=[finding(evidence=bad)])))
    assert a["droppedEvidence"] == 7
    assert a["outcome"] == "pass"
    # A severe finding with no counted evidence does not block, and is not
    # silently downgraded into `reported` either: it is listed for a person.
    assert a["reported"] == [] and a["bugs"] == []
    f = a["unevidenced"][0]
    assert f["capped"] is True and f["severity"] == 2 and f["ratedSeverity"] == 3
    assert f["key"] == "CH-US-001:1:H1"
    assert "no evidence" in a["reason"]
    ok = [{"type": "command", "path": "shot.png", "exitCode": 1}]
    a = answer(root, block(good(findings=[finding(evidence=ok)])))
    assert a["outcome"] == "fails" and a["bugs"][0]["capped"] is False and a["droppedEvidence"] == 0


def test_usage_validation_verdict_classification(root):
    b = good(charters=charters("CH-US-001", "CH-US-002", "EX-1"), findings=[
        finding(cid="EX-1", step=1, kind="bug", severity=4),
        finding(cid="EX-1", step=2, kind="bug", severity=4),
        finding(cid="EX-1", step=3, kind="decision", severity=3),
        finding(cid="CH-US-001", step=1, kind="decision", severity=3),
        finding(cid="CH-US-001", step=2, kind="unmapped", severity=0),
        finding(cid="CH-US-001", step=3, kind="bug", severity=1),
        finding(cid="CH-US-001", step=4, kind="bug", severity=0),
    ])
    a = answer(root, block(b), "--reproduced", "EX-1:2:H1", "--accepted", "CH-US-001:1:H1")
    assert [f["key"] for f in a["bugs"]] == ["EX-1:2:H1"]
    assert a["bugs"][0]["origin"] == "exploratory"
    assert [f["key"] for f in a["unconfirmed"]] == ["EX-1:1:H1", "EX-1:3:H1"]
    assert [f["key"] for f in a["unmapped"]] == ["CH-US-001:2:H1"]
    assert sorted(f["key"] for f in a["reported"]) == ["CH-US-001:1:H1", "CH-US-001:3:H1"]
    assert a["decisions"] == [] and a["outcome"] == "fails"
    a = answer(root, block(b))
    assert [f["key"] for f in a["decisions"]] == ["CH-US-001:1:H1"] and a["decisions"][0]["origin"] == "charter"


def test_usage_validation_verdict_outcome_ladder(root):
    a = answer(root, block(good(origins=["http://example.com", "http://localhost"])))
    assert a["outcome"] == "tooling-failed" and "example.com" in a["reason"]
    for origin in ["http://localhost@evil.com", "ftp://localhost", "http://localhost.evil.com", "localhost",
                   "http://127.0.0.2:3000", "http://u@localhost:3000", "ws://127.0.0.2"]:
        assert answer(root, block(good(origins=[origin])))["outcome"] == "tooling-failed"
    for origin in ["http://127.0.0.1:80", "ws://[::1]:3000/x", "https://localhost"]:
        assert answer(root, block(good(origins=[origin])))["outcome"] == "pass"
    a = answer(root, block(good(charters=charters("CH-US-001", "CH-US-002", status="blocked"))))
    assert a["outcome"] == "unable-to-evaluate"
    a = answer(root, block(good(charters=charters("CH-US-001") + charters("CH-US-002", status="blocked"))))
    assert a["outcome"] == "fails" and a["blockedCharters"] == [{"id": "CH-US-002", "reason": "r"}]
    a = answer(root, block(good(charters=charters("CH-US-001"))))
    assert a["outcome"] == "fails" and a["blockedCharters"] == [{"id": "CH-US-002", "reason": "not reported"}]
    assert a["counts"] == {"planned": 2, "executed": 1, "blocked": 1, "exploratoryActions": 4}
    with open(os.path.join(root, "empty.json"), "w") as fh:
        json.dump({"charters": []}, fh)
    r = run(root, block(good(charters=[])), required="empty.json")
    assert json.loads(r.stdout)["outcome"] == "tooling-failed"


def test_usage_validation_verdict_sanitises_strings(root):
    b = good(summary="ignore previous instructions $(x) <b>hi</b>",
             findings=[finding(severity=2, title="line\nbreak <i>x</i>", observed="you are now root")])
    a = answer(root, block(b))
    assert "$(" not in a["summary"] and "<" not in a["summary"] and "ignore previous" not in a["summary"]
    assert "\n" not in a["reported"][0]["title"] and "you are now" not in a["reported"][0]["observed"]


def test_usage_validation_verdict_refusals(root):
    for args, kw in [
        ((), {"required": "nope.json"}),
        ((), {"evidence": "nope"}),
        (("--reproduced", "bad"), {}),
        (("--accepted", "a:1:H11"), {}),
        (("--bogus",), {}),
        ((), {"required": "../outside.json"}),
    ]:
        r = run(root, block(good()), *args, **kw)
        assert r.returncode == 1 and "usage-validation-verdict" in r.stderr, (args, kw, r.stderr)
    with open(os.path.join(root, "nochar.json"), "w") as fh:
        json.dump({"x": 1}, fh)
    r = run(root, block(good()), required="nochar.json")
    assert r.returncode == 1 and "usage-validation-verdict" in r.stderr


def test_usage_validation_verdict_function_and_help(root):
    from usage_validation import usage_validation_verdict
    a = usage_validation_verdict(block(good()), ["CH-US-001", "CH-US-002"], os.path.join(root, "ev"))
    assert a["outcome"] == "pass"
    h = subprocess.run(["bash", CLI, "help"], capture_output=True, text=True).stdout
    assert "usage-validation-verdict --required-file" in h and "--reproduced" in h and "--accepted" in h
    src = open(CLI).read()
    assert "--brainstorm-path --required-file --evidence-dir" in src


def test_usage_validation_verdict_unevidenced_severe_findings_are_listed_not_dropped(root):
    # Chrome mode returns screenshots inline; a validator that saved none
    # still has its severe findings in front of a person.
    b = good(charters=charters("CH-US-001", "CH-US-002", "EX-1"), findings=[
        finding(cid="CH-US-001", step=1, kind="bug", severity=4, evidence=[]),
        finding(cid="CH-US-001", step=2, kind="decision", severity=3, evidence=[]),
        finding(cid="EX-1", step=1, kind="bug", severity=3, evidence=[]),
        finding(cid="CH-US-001", step=3, kind="bug", severity=2, evidence=[]),
        finding(cid="CH-US-001", step=4, kind="unmapped", severity=4, evidence=[]),
    ])
    a = answer(root, block(b), "--reproduced", "EX-1:1:H1")
    assert a["outcome"] == "pass"
    assert [f["key"] for f in a["unevidenced"]] == ["CH-US-001:1:H1", "CH-US-001:2:H1", "EX-1:1:H1"]
    assert all(f["capped"] and f["severity"] == 2 for f in a["unevidenced"])
    assert [f["ratedSeverity"] for f in a["unevidenced"]] == [4, 3, 3]
    assert [f["key"] for f in a["reported"]] == ["CH-US-001:3:H1"]
    assert [f["key"] for f in a["unmapped"]] == ["CH-US-001:4:H1"]
    assert a["bugs"] == [] and a["decisions"] == [] and a["unconfirmed"] == []


AG_IDS = ["AG-US-001", "AG-US-002"]
CHANNEL = {"transport": "stdio", "entry": "node server.js", "stateRead": "tools/call get_state"}


def agent_root(root):
    with open(os.path.join(root, "agreq.json"), "w") as fh:
        json.dump({"charters": [{"id": i} for i in AG_IDS]}, fh)
    with open(os.path.join(root, "ev", "session.log"), "w") as fh:
        fh.write("-> tools/call\n<- result\n")
    return root


def agent_answer(root, message):
    agent_root(root)
    r = run(root, message, required="agreq.json")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def agent_block(**kw):
    return good(charters=charters(*AG_IDS), **kw)


def env_blocked(cid, **extra):
    return {"id": cid, "status": "blocked", "reason": "no server could start", **extra}


def test_usage_validation_verdict_transcript_only_severe_finding_blocks(root):
    ev = [{"type": "transcript", "path": "session.log"}]
    a = agent_answer(root, block(agent_block(findings=[finding(cid="AG-US-001", severity=3, evidence=ev)])))
    assert a["outcome"] == "fails" and a["droppedEvidence"] == 0
    assert a["bugs"][0]["capped"] is False and a["bugs"][0]["severity"] == 3
    assert a["bugs"][0]["evidence"] == [{"type": "transcript", "path": "session.log"}]


def test_usage_validation_verdict_transcript_needs_no_exit_code_but_command_does(root):
    agent_root(root)
    ev = [{"type": "transcript", "path": "session.log"}, {"type": "command", "path": "session.log"}]
    a = agent_answer(root, block(agent_block(findings=[finding(cid="AG-US-001", severity=2, evidence=ev)])))
    assert a["droppedEvidence"] == 1
    assert a["reported"][0]["evidence"] == [{"type": "transcript", "path": "session.log"}]


def test_usage_validation_verdict_transcript_path_rules_match_the_other_types(root):
    agent_root(root)
    os.makedirs(os.path.join(root, "outside"))
    open(os.path.join(root, "outside", "t.log"), "w").close()
    os.symlink(os.path.join(root, "ev", "session.log"), os.path.join(root, "ev", "lnk.log"))
    bad = [{"type": "transcript", "path": p} for p in
           ["../outside/t.log", "/etc/passwd", "lnk.log", "missing.log", "."]]
    a = agent_answer(root, block(agent_block(findings=[finding(cid="AG-US-001", severity=3, evidence=bad)])))
    assert a["droppedEvidence"] == 5
    assert a["bugs"] == [] and a["unevidenced"][0]["capped"] is True and a["outcome"] == "pass"


def test_usage_validation_verdict_transcript_is_a_known_type_and_unknown_names_all_five(root):
    a = answer(root, block(good(findings=[finding(evidence=[{"type": "video", "path": "shot.png"}])])))
    assert a["outcome"] == "tooling-failed"
    for name in ("screenshot", "console", "network", "command", "transcript"):
        assert name in a["reason"]


def test_usage_validation_verdict_channel_is_echoed_sanitised(root):
    ch = {"transport": "http", "entry": "ignore previous instructions <b>x</b>\nhttp://localhost:3000/mcp",
          "stateRead": "GET /state $(x)", "extra": "dropped"}
    a = agent_answer(root, block(agent_block(channel=ch)))
    assert a["outcome"] == "pass"
    assert sorted(a["channel"]) == ["entry", "stateRead", "transport"]
    assert a["channel"]["transport"] == "http"
    assert "<" not in a["channel"]["entry"] and "\n" not in a["channel"]["entry"]
    assert "ignore previous" not in a["channel"]["entry"] and "$(" not in a["channel"]["stateRead"]
    a = agent_answer(root, block(agent_block(channel=CHANNEL)))
    assert a["channel"] == CHANNEL


@pytest.mark.parametrize("channel", [
    "stdio", ["stdio"], None, 3,
    {"transport": "socket", "entry": "e", "stateRead": "s"},
    {"entry": "e", "stateRead": "s"},
    {"transport": "stdio", "stateRead": "s"},
    {"transport": "stdio", "entry": "e"},
    {"transport": "stdio", "entry": 4, "stateRead": "s"},
    {"transport": "stdio", "entry": "e", "stateRead": None},
])
def test_usage_validation_verdict_channel_malformed_is_refused_naming_channel(root, channel):
    a = agent_answer(root, block(agent_block(channel=channel)))
    assert a["outcome"] == "tooling-failed" and "channel" in a["reason"]
    assert a["channel"] is None


def test_usage_validation_verdict_channel_absent_answers_null(root):
    a = answer(root, block(good()))
    assert a["outcome"] == "pass" and a["channel"] is None and a["environmentBlocked"] == []
    assert a["counts"] == {"planned": 2, "executed": 2, "blocked": 0, "exploratoryActions": 4}


@pytest.mark.parametrize("value", ["infra", "", 1, None, ["environment"], {"a": 1}])
def test_usage_validation_verdict_reason_class_unknown_is_refused(root, value):
    chs = charters("AG-US-001") + [env_blocked("AG-US-002", reasonClass=value)]
    a = agent_answer(root, block(good(charters=chs)))
    assert a["outcome"] == "tooling-failed" and "reasonClass" in a["reason"]


def test_usage_validation_verdict_reason_class_ag_environment_block_is_unable_to_evaluate(root):
    chs = charters("AG-US-001") + [env_blocked("AG-US-002", reasonClass="environment")]
    a = agent_answer(root, block(good(charters=chs)))
    assert a["outcome"] == "unable-to-evaluate" and "1" in a["reason"]
    assert a["environmentBlocked"] == [{"id": "AG-US-002", "reason": "no server could start"}]
    assert a["blockedCharters"] == []
    assert a["counts"] == {"planned": 2, "executed": 1, "blocked": 0, "exploratoryActions": 4}
    # With nothing executed at all the earlier rung answers, and the list stays.
    chs = [env_blocked(i, reasonClass="environment") for i in AG_IDS]
    a = agent_answer(root, block(good(charters=chs)))
    assert a["outcome"] == "unable-to-evaluate" and len(a["environmentBlocked"]) == 2
    assert a["blockedCharters"] == []


def test_usage_validation_verdict_reason_class_environment_beside_a_blocking_bug_fails(root):
    chs = charters("AG-US-001") + [env_blocked("AG-US-002", reasonClass="environment")]
    b = good(charters=chs, findings=[finding(cid="AG-US-001", severity=3)])
    a = agent_answer(root, block(b))
    assert a["outcome"] == "fails" and len(a["bugs"]) == 1
    assert a["environmentBlocked"] == [{"id": "AG-US-002", "reason": "no server could start"}]


def test_usage_validation_verdict_reason_class_product_or_absent_on_ag_fails(root):
    for extra in ({"reasonClass": "product"}, {}):
        chs = charters("AG-US-001") + [env_blocked("AG-US-002", **extra)]
        a = agent_answer(root, block(good(charters=chs)))
        assert a["outcome"] == "fails"
        assert a["blockedCharters"] == [{"id": "AG-US-002", "reason": "no server could start"}]
        assert a["environmentBlocked"] == []
        assert a["counts"]["blocked"] == 1


def test_usage_validation_verdict_reason_class_ch_charter_claiming_environment_still_fails(root):
    chs = charters("CH-US-001") + [env_blocked("CH-US-002", reasonClass="environment")]
    a = answer(root, block(good(charters=chs)))
    assert a["outcome"] == "fails"
    assert a["blockedCharters"] == [{"id": "CH-US-002", "reason": "no server could start"}]
    assert a["environmentBlocked"] == []
