"""Tests for the Usage Validation Agent Consumer reference.

`commands/references/execute/usage-validation-agent-consumer.md` carries five
marked bash blocks: `usage-agent-route`, `usage-agent-sweep`,
`usage-agent-channel`, `usage-agent-combine` and `usage-agent-record-parts`.
Each is extracted between its `# <name>:begin` / `# <name>:end` lines and run
under bash and zsh against a stub CLI that logs its arguments. One case runs the
channel block against the real `aimi-cli.sh` to show a stored web recipe keeps
its `serve`. The text cases pin the spawn, the questions and the wiring.
"""

import json
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

import execute_text

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "scripts" / "aimi-cli.sh"
STEP = ROOT / "commands" / "references" / "execute" / "usage-validation-agent-consumer.md"
LOOP = ROOT / "commands" / "references" / "execute" / "usage-validation-loop.md"
TEXT = STEP.read_text(encoding="utf-8")
SHELLS = [s for s in ("bash", "zsh") if shutil.which(s)]
TF = "/x/plan-tasks.json"


def extract_block(name):
    lines = TEXT.splitlines()
    begin = [i for i, l in enumerate(lines) if l.strip() == "# %s:begin" % name]
    end = [i for i, l in enumerate(lines) if l.strip() == "# %s:end" % name]
    assert len(begin) == 1 and len(end) == 1 and begin[0] < end[0]
    return "\n".join(lines[begin[0] + 1 : end[0]]) + "\n"


def _exe(path, body):
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def run_block(tmp_path, shell, name, preamble, answers, cli=None, cwd=None):
    """answers: {verb: (exit, stdout)}; any other verb exits 9. Returns (proc, calls)."""
    log = tmp_path / "cli.log"
    if cli is None:
        cases = ""
        for verb, (code, out) in answers.items():
            (tmp_path / ("ans-" + verb)).write_text(out, encoding="utf-8")
            cases += '  %s) cat "%s"; exit %d ;;\n' % (verb, tmp_path / ("ans-" + verb), code)
        cli = tmp_path / "stub-cli.sh"
        _exe(cli, 'echo "$*" >> "%s"\ncase "$1" in\n%s  *) exit 9 ;;\nesac\n' % (log, cases))
    script = tmp_path / "block.sh"
    script.write_text('AIMI_CLI="%s"\nAIMI_ROOT="%s"\n' % (cli, tmp_path) + preamble + extract_block(name), encoding="utf-8")
    proc = subprocess.run([shutil.which(shell), str(script)], capture_output=True, text=True, timeout=120,
                          cwd=str(cwd or tmp_path))
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return proc, calls


SAVED = {
    "required": True,
    "projects": ["."],
    "charters": [
        {"id": "CH-US-001", "kind": "web", "validator": "usage", "project": "web"},
        {"id": "CH-US-002", "kind": "cli", "validator": "usage", "project": "web"},
        {"id": "AG-US-003", "kind": "mcp", "validator": "agent-consumer", "project": "api",
         "surfaces": [{"kind": "mcp", "tools": ["add_note"]}]},
    ],
    "specs": {"businessSpec": None},
    "validators": {
        "usage": {"required": True, "skipKind": None, "reason": "usage ok", "charters": 2},
        "agent-consumer": {"required": True, "skipKind": None, "reason": "agent ok", "charters": 1},
    },
}


# --- route ---------------------------------------------------------------------


def route(tmp_path, shell, saved, round_no="0"):
    ev = tmp_path / "ev"
    ev.mkdir(exist_ok=True)
    f = tmp_path / "saved.json"
    f.write_text(json.dumps(saved), encoding="utf-8")
    pre = 'USAGE_SAVED_FILE="%s"\nUSAGE_EVIDENCE_DIR="%s"\nUSAGE_ROUND="%s"\n' % (f, ev, round_no)
    proc, _ = run_block(tmp_path, shell, "usage-agent-route", pre, {})
    return proc, ev


@pytest.mark.parametrize("shell", SHELLS)
def test_route_block_splits_the_answer_by_validator(tmp_path, shell):
    proc, ev = route(tmp_path, shell, SAVED)
    uf, af = ev / "required-usage-r0.json", ev / "required-agent-consumer-r0.json"
    assert proc.stdout.strip() == ("usage-agent-route: round=0 usage=2 agent-consumer=1 usage-file=%s agent-file=%s" % (uf, af))
    usage, agent = json.loads(uf.read_text()), json.loads(af.read_text())
    assert [c["id"] for c in usage["charters"]] == ["CH-US-001", "CH-US-002"]
    assert [c["id"] for c in agent["charters"]] == ["AG-US-003"]
    for part in (usage, agent):  # every other field is kept
        assert part["validators"] == SAVED["validators"] and part["projects"] == ["."] and part["required"] is True
    assert agent["charters"][0]["surfaces"] == [{"kind": "mcp", "tools": ["add_note"]}]


@pytest.mark.parametrize("shell", SHELLS)
def test_route_block_limits_a_recheck_to_its_own_keys(tmp_path, shell):
    recheck = dict(SAVED, charters=[c for c in SAVED["charters"] if c["id"] in ("CH-US-002", "AG-US-003")])
    proc, ev = route(tmp_path, shell, recheck, "1")
    assert "round=1 usage=1 agent-consumer=1" in proc.stdout
    assert [c["id"] for c in json.loads((ev / "required-usage-r1.json").read_text())["charters"]] == ["CH-US-002"]
    # A charter with no validator is a usage charter; a part with none is an empty list, not an error.
    old = dict(SAVED, charters=[{"id": "CH-US-001", "kind": "web"}])
    proc, ev = route(tmp_path, shell, old, "2")
    assert "round=2 usage=1 agent-consumer=0" in proc.stdout
    assert json.loads((ev / "required-agent-consumer-r2.json").read_text())["charters"] == []


@pytest.mark.parametrize("shell", SHELLS)
def test_route_block_failing_to_read_prints_failed(tmp_path, shell):
    proc, _ = route(tmp_path, shell, {"required": True})  # no charters key
    assert proc.stdout.strip() == "usage-agent-route: failed" and proc.returncode == 1


# --- sweep ---------------------------------------------------------------------


@pytest.mark.parametrize("shell", SHELLS)
def test_sweep_block_reports_each_list_after_a_spawn(tmp_path, shell):
    sweep = json.dumps({"swept": [11, 12], "orphaned": [13], "gone": [], "refused": [{"pid": 4, "reason": "x"}]})
    proc, calls = run_block(tmp_path, shell, "usage-agent-sweep", 'USAGE_EVIDENCE_DIR="/p/ev"\n',
                            {"usage-sweep": (0, sweep)})
    assert calls == ["usage-sweep --evidence-dir /p/ev"]
    assert proc.stdout.strip() == "usage-agent-sweep: swept=2 orphaned=1 gone=0 refused=1"


@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("code,out", [(1, ""), (2, '{"swept": []}'), (0, ""), (0, "not json")])
def test_sweep_block_a_failed_sweep_makes_the_round_tooling_failed(tmp_path, shell, code, out):
    proc, _ = run_block(tmp_path, shell, "usage-agent-sweep", 'USAGE_EVIDENCE_DIR="/p/ev"\n', {"usage-sweep": (code, out)})
    assert proc.stdout.strip() == "usage-agent-sweep: failed"
    # The prose ties that line to the round's outcome.
    assert "`usage-agent-sweep: failed` line makes that round's agent-consumer outcome `tooling-failed`" in TEXT


# --- combine -------------------------------------------------------------------


def combine(tmp_path, shell, usage, agent, mode):
    pre = ('USAGE_PART_USAGE="%s"\nUSAGE_PART_USAGE_ROUNDS="1"\nUSAGE_PART_USAGE_REVIEW=".aimi/reviews/u.md"\n'
           'USAGE_PART_AGENT="%s"\nUSAGE_PART_AGENT_ROUNDS="2"\nUSAGE_PART_AGENT_REVIEW=".aimi/reviews/a.md"\n'
           'USAGE_COMBINE_PRINT="%s"\n' % (usage, agent, mode))
    proc, _ = run_block(tmp_path, shell, "usage-agent-combine", pre, {})
    return proc.stdout.splitlines()


@pytest.mark.parametrize("shell", SHELLS)
def test_combine_block_orders_tooling_failed_fails_unable_pass(tmp_path, shell):
    order = ["tooling-failed", "fails", "unable-to-evaluate", "pass"]
    for i, first in enumerate(order):
        for second in order:
            want = order[min(i, order.index(second))]
            for a, b in ((first, second), (second, first)):
                assert combine(tmp_path, shell, a, b, "outcome") == ["usage-loop-combined: outcome=" + want], (a, b)
    # One part alone, nothing run, and an unknown word.
    assert combine(tmp_path, shell, "", "pass", "outcome") == ["usage-loop-combined: outcome=pass"]
    assert combine(tmp_path, shell, "fails", "", "outcome") == ["usage-loop-combined: outcome=fails"]
    assert combine(tmp_path, shell, "", "", "outcome") == ["usage-loop-combined: outcome=unable-to-evaluate"]
    assert combine(tmp_path, shell, "weird", "pass", "outcome") == ["usage-loop-combined: outcome=tooling-failed"]


@pytest.mark.parametrize("shell", SHELLS)
def test_combine_block_prints_a_part_line_only_for_a_validator_that_ran(tmp_path, shell):
    assert combine(tmp_path, shell, "fails", "pass", "parts") == [
        "usage-loop-part: validator=usage outcome=fails rounds=1 review=.aimi/reviews/u.md",
        "usage-loop-part: validator=agent-consumer outcome=pass rounds=2 review=.aimi/reviews/a.md",
    ]
    assert combine(tmp_path, shell, "", "pass", "parts") == [
        "usage-loop-part: validator=agent-consumer outcome=pass rounds=2 review=.aimi/reviews/a.md"]


# --- channel -------------------------------------------------------------------

CHANNEL = {"transport": "stdio", "entry": "node dist/server.js", "stateRead": "node dist/dump.js"}


def channel_pre(tmp_path, step, channel):
    f = tmp_path / "agent.json"
    f.write_text(json.dumps({"charters": [{"id": "AG-US-003", "project": "api"}]}), encoding="utf-8")
    return 'USAGE_CHANNEL_STEP="%s"\nUSAGE_AGENT_FILE="%s"\nUSAGE_CHANNEL_JSON=\'%s\'\n' % (step, f, json.dumps(channel))


def recipe_answer(recipe):
    return json.dumps({"status": "recorded" if recipe else "absent", "project": "api", "recipe": recipe})


@pytest.mark.parametrize("shell", SHELLS)
def test_channel_block_asks_only_for_a_reported_channel_with_none_recorded(tmp_path, shell):
    absent = {"usage-recipe-get": (0, recipe_answer(None))}
    proc, calls = run_block(tmp_path, shell, "usage-agent-channel", channel_pre(tmp_path, "check", CHANNEL), absent)
    assert proc.stdout.strip() == ("usage-agent-channel: ask project=api transport=stdio entry=node dist/server.js "
                                   "stateRead=node dist/dump.js")
    assert calls == ["usage-recipe-get --project api"]
    for sub, channel, recipe in (("null", None, None), ("held", CHANNEL, {"agentChannel": CHANNEL})):
        d = tmp_path / sub
        d.mkdir()
        proc, _ = run_block(d, shell, "usage-agent-channel", channel_pre(d, "check", channel),
                            {"usage-recipe-get": (0, recipe_answer(recipe))})
        assert proc.stdout.strip() == "usage-agent-channel: skip"


@pytest.mark.parametrize("shell", SHELLS)
def test_channel_block_records_agent_only_and_keeps_a_web_recipe(tmp_path, shell):
    # Against a stub: exactly the agent flags, none of --agent-store or --agent-env.
    web = {"serve": "npm run dev", "ready": "/"}
    answers = {"usage-recipe-get": (0, recipe_answer(web)), "usage-recipe-record": (0, '{"status": "recorded"}')}
    proc, calls = run_block(tmp_path, shell, "usage-agent-channel", channel_pre(tmp_path, "record", CHANNEL), answers)
    assert calls[-1] == ("usage-recipe-record --project api --agent-only --agent-transport stdio "
                         "--agent-entry node dist/server.js --agent-state-read node dist/dump.js")
    assert proc.stdout.strip() == "usage-agent-channel: recorded project=api transport=stdio"
    # A stored store and env are restated, never dropped.
    held = {"serve": "npm run dev", "ready": "/", "agentChannel": dict(CHANNEL, store="notes", env=["A_KEY", "B_KEY"])}
    d = tmp_path / "held"
    d.mkdir()
    _, calls = run_block(d, shell, "usage-agent-channel", channel_pre(d, "record", CHANNEL),
                         {"usage-recipe-get": (0, recipe_answer(held)), "usage-recipe-record": (0, "{}")})
    assert calls[-1].endswith("--agent-state-read node dist/dump.js --agent-store notes --agent-env A_KEY --agent-env B_KEY")


@pytest.mark.parametrize("shell", SHELLS)
def test_channel_block_record_against_the_real_cli_leaves_serve_in_place(tmp_path, shell):
    (tmp_path / ".aimi").mkdir()
    base = [str(CLI), "usage-recipe-record", "--project", "api"]
    subprocess.run(base + ["--serve", "npm run dev", "--ready", "/"], cwd=tmp_path, check=True, capture_output=True, text=True)
    proc, _ = run_block(tmp_path, shell, "usage-agent-channel", channel_pre(tmp_path, "record", CHANNEL), {}, cli=CLI)
    assert proc.stdout.strip() == "usage-agent-channel: recorded project=api transport=stdio"
    got = json.loads(subprocess.run([str(CLI), "usage-recipe-get", "--project", "api"], cwd=tmp_path, check=True,
                                    capture_output=True, text=True).stdout)
    assert got["recipe"]["serve"] == "npm run dev" and got["recipe"]["ready"] == "/"
    assert got["recipe"]["agentChannel"] == CHANNEL


@pytest.mark.parametrize("shell", SHELLS)
def test_channel_block_a_refused_record_never_fails_the_loop(tmp_path, shell):
    script = tmp_path / "refusing-cli.sh"
    _exe(script, 'case "$1" in\n  usage-recipe-get) echo \'{"status":"absent","recipe":null}\' ;;\n'
                 '  usage-recipe-record) echo "Error: usage-recipe-record: config is tracked by git" >&2; exit 1 ;;\nesac\n')
    proc, _ = run_block(tmp_path, shell, "usage-agent-channel", channel_pre(tmp_path, "record", CHANNEL), {}, cli=script)
    assert proc.returncode == 0
    assert proc.stdout.strip() == "usage-agent-channel: not-recorded — Error: usage-recipe-record: config is tracked by git"
    # A verdict channel missing a field is refused here, before the verb is called.
    d = tmp_path / "short"
    d.mkdir()
    proc, calls = run_block(d, shell, "usage-agent-channel",
                            channel_pre(d, "record", {"transport": "stdio", "entry": "x"}),
                            {"usage-recipe-get": (0, recipe_answer(None))})
    assert proc.stdout.startswith("usage-agent-channel: not-recorded")
    assert not any(c.startswith("usage-recipe-record") for c in calls)


# --- record parts --------------------------------------------------------------


def parts_pre(tmp_path, mode, lines, findings="{}", reason="1 blocking bug(s)", saved=SAVED, reviews=()):
    f = tmp_path / "saved.json"
    f.write_text(json.dumps(saved), encoding="utf-8")
    for r in reviews:
        p = tmp_path / r
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("review", encoding="utf-8")
    return ('USAGE_RECORD_MODE="%s"\nRUN_TASKS_FILE="%s"\nUSAGE_FEATURE="feat"\nUSAGE_PHASE_ID="2"\n'
            'USAGE_SAVED_FILE="%s"\nUSAGE_LOOP_REASON="%s"\n'
            "USAGE_LOOP_FINDINGS=$(cat <<'E1'\n%s\nE1\n)\nUSAGE_PART_LINES=$(cat <<'E2'\n%s\nE2\n)\n"
            % (mode, TF, f, reason, findings, "\n".join(lines)))


BOTH = ["usage-loop-part: validator=usage outcome=pass rounds=1 review=.aimi/reviews/u.md",
        "usage-loop-part: validator=agent-consumer outcome=fails rounds=2 review=.aimi/reviews/a.md"]


@pytest.mark.parametrize("shell", SHELLS)
def test_record_parts_block_writes_each_validator_in_both_scopes(tmp_path, shell):
    findings = json.dumps({"CH-US-001:1:H1": {"status": "fixed", "reason": "r"},
                           "AG-US-003:2:H1": {"status": "open", "reason": "o"}})
    pre = parts_pre(tmp_path, "flat", BOTH, findings, reviews=[".aimi/reviews/u.md", ".aimi/reviews/a.md"])
    proc, calls = run_block(tmp_path, shell, "usage-agent-record-parts", pre, {"usage-validation-record": (0, "{}")})
    uf, af = json.dumps({"CH-US-001:1:H1": {"status": "fixed", "reason": "r"}}, separators=(",", ":")), \
        json.dumps({"AG-US-003:2:H1": {"status": "open", "reason": "o"}}, separators=(",", ":"))
    assert calls == [
        "usage-validation-record --tasks-file %s --validator usage --status passed --rounds 1 --findings-json %s "
        "--review .aimi/reviews/u.md" % (TF, uf),
        "usage-validation-record --tasks-file %s --validator agent-consumer --status failing --reason 1 blocking bug(s) "
        "--rounds 2 --findings-json %s --review .aimi/reviews/a.md" % (TF, af),
    ]
    assert proc.stdout.splitlines() == ["usage-agent-record-parts: recorded validator=usage",
                                        "usage-agent-record-parts: recorded validator=agent-consumer"]
    d = tmp_path / "phase"
    d.mkdir()
    pre = parts_pre(d, "phase", BOTH)
    _, calls = run_block(d, shell, "usage-agent-record-parts", pre, {"roadmap-record-usage-validation": (0, "{}")})
    assert calls[0] == "roadmap-record-usage-validation --feature feat --phase 2 --validator usage --status passed --rounds 1"
    assert calls[1].startswith("roadmap-record-usage-validation --feature feat --phase 2 --validator agent-consumer --status failing")
    assert "--review" not in " ".join(calls) and "--tasks-file" not in " ".join(calls)  # the review files do not exist


@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("outcome", ["unable-to-evaluate", "tooling-failed", "odd"])
def test_record_parts_block_a_part_that_learned_nothing_is_skipped_unable(tmp_path, shell, outcome):
    lines = ["usage-loop-part: validator=agent-consumer outcome=%s rounds=0 review=" % outcome]
    pre = parts_pre(tmp_path, "flat", lines, reason="")
    _, calls = run_block(tmp_path, shell, "usage-agent-record-parts", pre, {"usage-validation-record": (0, "{}")})
    assert calls[1] == ("usage-validation-record --tasks-file %s --validator agent-consumer --status skipped "
                        "--kind unable-to-evaluate --reason agent-consumer validation ended %s --rounds 0" % (TF, outcome))


@pytest.mark.parametrize("shell", SHELLS)
def test_record_parts_block_a_part_that_did_not_run_records_the_answers_skip(tmp_path, shell):
    saved = json.loads(json.dumps(SAVED))
    saved["validators"]["usage"] = {"required": False, "skipKind": "not-applicable", "reason": "no usage surface", "charters": 0}
    saved["validators"]["agent-consumer"] = {"required": True, "skipKind": None, "reason": "", "charters": 1}
    lines = [BOTH[1]]
    pre = parts_pre(tmp_path, "flat", lines, saved=saved)
    _, calls = run_block(tmp_path, shell, "usage-agent-record-parts", pre, {"usage-validation-record": (0, "{}")})
    assert calls[0] == ("usage-validation-record --tasks-file %s --validator usage --status skipped "
                        "--kind not-applicable --reason no usage surface" % TF)
    # The agent part ran and fails: it is written second, as a part of its own.
    assert calls[1].startswith("usage-validation-record --tasks-file %s --validator agent-consumer --status failing" % TF)
    # No line at all for a part the answer left required: unable-to-evaluate, never a pass.
    d = tmp_path / "none"
    d.mkdir()
    _, calls = run_block(d, shell, "usage-agent-record-parts", parts_pre(d, "flat", [], saved=saved),
                         {"usage-validation-record": (0, "{}")})
    assert calls[1] == ("usage-validation-record --tasks-file %s --validator agent-consumer --status skipped "
                        "--kind unable-to-evaluate --reason did not run" % TF)


@pytest.mark.parametrize("shell", SHELLS)
def test_record_parts_block_kept_and_refused_writer_answers(tmp_path, shell):
    kept = '{"kept": "failing", "requested": {"status": "skipped"}}'
    pre = parts_pre(tmp_path, "flat", ["usage-loop-part: validator=usage outcome=tooling-failed rounds=0 review="])
    proc, _ = run_block(tmp_path, shell, "usage-agent-record-parts", pre, {"usage-validation-record": (0, kept)})
    assert proc.stdout.splitlines()[0] == "usage-agent-record-parts: kept failing validator=usage"
    assert proc.returncode == 0
    d = tmp_path / "refused"
    d.mkdir()
    proc, _ = run_block(d, shell, "usage-agent-record-parts", parts_pre(d, "flat", BOTH), {"usage-validation-record": (1, "")})
    assert proc.stdout.splitlines() == ["usage-agent-record-parts: tooling-failed validator=usage",
                                        "usage-agent-record-parts: tooling-failed validator=agent-consumer"]


@pytest.mark.parametrize("shell", SHELLS)
def test_record_parts_block_restates_the_loop_findings(tmp_path, shell):
    """The loop's usage-loop-findings: object reaches each part write as --findings-json, split by the
    validator that owns the key, so an accepted decision survives into a re-run; `{}` passes no flag."""
    findings = {"CH-US-001:1:H1": {"status": "accepted", "reason": "known"},
                "AG-US-003:2:H1": {"status": "accepted", "reason": "by design"},
                "AG-US-003:2:H2": {"status": "open", "reason": "o"}}
    pre = parts_pre(tmp_path, "flat", BOTH, json.dumps(findings))
    _, calls = run_block(tmp_path, shell, "usage-agent-record-parts", pre, {"usage-validation-record": (0, "{}")})
    flags = []
    for call in calls:
        assert call.count("--findings-json ") == 1
        flags.append(json.loads(call.split("--findings-json ", 1)[1].split(" --review")[0]))
    assert flags[0] == {"CH-US-001:1:H1": findings["CH-US-001:1:H1"]}
    assert flags[1] == {k: v for k, v in findings.items() if k.startswith("AG-")}
    # An empty object passes no flag on either write.
    d = tmp_path / "empty"
    d.mkdir()
    _, calls = run_block(d, shell, "usage-agent-record-parts", parts_pre(d, "flat", BOTH, "{}"), {"usage-validation-record": (0, "{}")})
    assert len(calls) == 2 and not any("--findings-json" in c for c in calls)
    # Phase mode restates them the same way.
    d = tmp_path / "phase"
    d.mkdir()
    _, calls = run_block(d, shell, "usage-agent-record-parts", parts_pre(d, "phase", BOTH, json.dumps(findings)),
                         {"roadmap-record-usage-validation": (0, "{}")})
    assert all("--findings-json" in c for c in calls) and len(calls) == 2


# --- text and wiring -----------------------------------------------------------


def _size_budget(relpath):
    """The step's byte budget from command-size-baseline.txt, 16384 when it has no line."""
    baseline = ROOT / "scripts" / "command-size-baseline.txt"
    for line in baseline.read_text(encoding="utf-8").splitlines():
        fields = line.split("\t")
        if len(fields) >= 2 and fields[0] == relpath:
            return int(fields[1].split("#")[0].strip())
    return 16384


def test_agent_consumer_text_header_size_and_resolution():
    lines = TEXT.splitlines()
    loop_lines = LOOP.read_text(encoding="utf-8").splitlines()
    assert lines[2] == loop_lines[2] and lines[3] == loop_lines[3] and "Artifact Language Rule" in lines[3]
    assert len(TEXT.encode("utf-8")) <= _size_budget("references/execute/usage-validation-agent-consumer.md")
    cat_line = ('AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null '
                '|| cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)')
    blocks = re.findall(r"```bash\n(.*?)```", TEXT, re.S)
    assert len(blocks) >= 5
    for block in blocks:
        assert cat_line in block
    for m in re.finditer(r"jq [^\n|]*", TEXT):  # jq reads a pipe, never a file operand
        assert "<" not in m.group(0).split("'")[-1]


def test_agent_consumer_text_spawn_and_questions():
    lines = TEXT.splitlines()
    i = next(n for n, l in enumerate(lines) if l.strip() == 'model: <AGENT_MODELS.review when not "inherit">,')
    assert lines[i + 1].strip() == 'effort: <AGENT_EFFORTS.review when not "inherit">,'
    assert 'subagent_type: "aimi-engineering:review:aimi-agent-consumer-validator"' in TEXT
    spawn = TEXT[TEXT.index("Task("): TEXT.index("```", TEXT.index("Task("))]
    for name in ("CHARTERS", "TASKS_FILE", "EVIDENCE_DIR", "WORKDIRS", "ORIGINS", "CLI", "RUN_ID",
                 "CHANNEL", "SIMULATIONS", "STORE", "RECHECK"):
        assert name in spawn, name
    for needle in ("recipe.agentChannel", "recipe.simulations", "never beside it", "`USAGE_REVIEW_KIND=agent-usage-validation`",
                   "`agent-usage-validation-r<k>`", "Use **AskUserQuestion**", "A — Confirm and record (Recommended)", "B — Correct the channel",
                   "C — Do not record", "agent-mode: usage-agent-channel used for this run only",
                   "not a fix round", "counts rounds, not validators", "only the validators that own a key",
                   "ONE fix round per round number", "usage=0", "reasonClass", "`--agent-only`"):
        assert needle in TEXT, needle
    # The agent-mode and channel rules never record under agent mode.
    assert "nothing is asked or recorded" in TEXT


def test_agent_consumer_router_entry_rows_and_measure_row():
    router = (ROOT / "commands" / "execute.md").read_text(encoding="utf-8")
    assert router.count("references/execute/usage-validation-agent-consumer.md in full") == 1
    loop = router.index("## Usage Validation Loop")
    entry = router.index("## Usage Validation Agent Consumer")
    audit = router.index("## Open Audit Findings")
    assert loop < entry < audit
    body = router[entry:audit]
    assert "Applies when:" in body and "PHASE_MODE" in body and "SPAWNED_SPLIT_TASK=phase-split-sub-orchestrator" in body
    rows = {l.split("|")[1].strip(): l.split("|") for l in router.splitlines()
            if l.startswith("| flat-split-child") or l.startswith("| phase-split-sub-orchestrator")}
    assert "Usage Validation Agent Consumer" in rows["flat-split-child"][3]
    assert "Usage Validation Agent Consumer" not in rows["flat-split-child"][4]
    assert "Usage Validation Agent Consumer" in rows["phase-split-sub-orchestrator"][4]
    assert "Usage Validation Agent Consumer" not in rows["phase-split-sub-orchestrator"][3]
    assert "usage-validation-agent-consumer.md" in execute_text.execute_text()
    src = (ROOT / "scripts" / "tests" / "measure_execute_reads.py").read_text(encoding="utf-8")
    assert src.count('"usage-validation-agent-consumer.md": FLAT,') == 1
    # The loop names the entry at both hand-off points and parametrises the review kind.
    loop_text = LOOP.read_text(encoding="utf-8")
    assert loop_text.count("Usage Validation Agent Consumer") >= 2
    assert '${USAGE_REVIEW_KIND:-usage-validation}-r$USAGE_ROUND' in loop_text
