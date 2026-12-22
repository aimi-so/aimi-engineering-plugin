"""Tests for the Usage Validation Agent Surfaces reference.

`commands/references/execute/usage-validation-agent-surfaces.md` carries four
marked bash blocks: `usage-agent-surfaces-check`, `usage-agent-surfaces-record`,
`usage-agent-env` and `usage-agent-only-answer`. Each is extracted between its
`# <name>:begin` / `# <name>:end` lines and run under bash and zsh against a
stub CLI that logs its arguments. The check block also runs against throwaway
git repositories (the base is read from a real reflog) and, once, against the
real `usage-agent-diff` verb. The text cases pin the question, the agent-mode
line and the wiring.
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
STEP = ROOT / "commands" / "references" / "execute" / "usage-validation-agent-surfaces.md"
TEXT = STEP.read_text(encoding="utf-8")
ROUTER = (ROOT / "commands" / "execute.md").read_text(encoding="utf-8")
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


def make_stub(tmp_path, answers, real_verbs=()):
    """answers: {verb: (exit, stdout)}, or {verb: {last-arg: (exit, stdout)}} to answer per last argument.
    Any other verb exits 9; a verb in real_verbs is forwarded to the real aimi-cli.sh."""
    log = tmp_path / "cli.log"
    cases = ""
    for verb, spec in answers.items():
        per_arg = spec if isinstance(spec, dict) else {None: spec}
        for key, (code, out) in per_arg.items():
            name = "ans-%s-%s" % (verb, re.sub(r"[^A-Za-z0-9]", "_", key) if key else "any")
            (tmp_path / name).write_text(out, encoding="utf-8")
        branches = ""
        for key, (code, _out) in per_arg.items():
            if key is None:
                continue
            name = "ans-%s-%s" % (verb, re.sub(r"[^A-Za-z0-9]", "_", key))
            branches += '    "%s") cat "%s"; exit %d ;;\n' % (key, tmp_path / name, code)
        if None in per_arg:
            code = per_arg[None][0]
            branches += '    *) cat "%s"; exit %d ;;\n' % (tmp_path / ("ans-%s-any" % verb), code)
        else:
            branches += "    *) exit 9 ;;\n"
        cases += '  %s) for last; do :; done; case "$last" in\n%s  esac ;;\n' % (verb, branches)
    for verb in real_verbs:
        cases += '  %s) exec bash "%s" "$@" ;;\n' % (verb, CLI)
    cli = tmp_path / "stub-cli.sh"
    _exe(cli, 'echo "$*" >> "%s"\ncase "$1" in\n%s  *) exit 9 ;;\nesac\n' % (log, cases))
    return cli, log


def run_block(tmp_path, shell, name, preamble, answers, real_verbs=(), cwd=None, root=None):
    (tmp_path / ".aimi").mkdir(exist_ok=True)
    cli, log = make_stub(tmp_path, answers, real_verbs)
    script = tmp_path / ("block-%s.sh" % name)
    script.write_text('AIMI_CLI="%s"\nAIMI_ROOT="%s"\n' % (cli, root or tmp_path) + preamble + extract_block(name), encoding="utf-8")
    proc = subprocess.run([shutil.which(shell), str(script)], capture_output=True, text=True, timeout=120, cwd=str(cwd or tmp_path))
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return proc, calls


def answer(agent=0, skip=None, agent_skip=None, members=1, projects=("."), usage=1, **over):
    charters = [{"id": "CH-US-%03d" % n, "kind": "web", "validator": "usage", "project": "."} for n in range(usage)]
    charters += [{"id": "AG-US-%03d" % n, "kind": "mcp", "validator": "agent-consumer", "project": "."} for n in range(agent)]
    base = {"required": bool(usage or agent), "skipKind": skip, "reason": "ok", "members": members, "projects": list(projects),
            "charters": charters,
            "validators": {"usage": {"required": usage > 0, "skipKind": None if usage else "not-applicable",
                                     "reason": "usage reason", "charters": usage},
                           "agent-consumer": {"required": agent > 0, "skipKind": agent_skip if agent == 0 else None,
                                              "reason": "no agent surface", "charters": agent}}}
    base.update(over)
    return json.dumps(base)


def stored(part=None, status="skipped", kind="unable-to-evaluate", reason=""):
    rec = {"status": status}
    if part:
        rec["validators"] = {"agent-consumer": {"status": status, "kind": kind, "reason": reason}}
        rec.update({"kind": kind, "reason": reason})
    return json.dumps({"status": "recorded", "record": rec})


CHECK_PRE = ('USAGE_RECORD_MODE="flat"\nRUN_TASKS_FILE="%s"\nUSAGE_FEATURE="feat"\nUSAGE_PHASE_ID="2"\n'
             'USAGE_CONTAINER="false"\nUSAGE_RUN_BRANCH="feat/run"\nUSAGE_START_COMMIT=""\n' % TF)


def surface_lines(proc):
    return [l for l in proc.stdout.splitlines() if l.startswith("usage-agent-surface: ")]


# --- check ---------------------------------------------------------------------


@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("ans", [answer(agent=1), answer(agent_skip="disabled-by-operator", skip="disabled-by-operator", usage=0),
                                 answer(members=0, usage=0, agent_skip="not-applicable")])
def test_check_block_skips_when_agent_charters_exist_or_validation_is_off(tmp_path, shell, ans):
    proc, calls = run_block(tmp_path, shell, "usage-agent-surfaces-check", CHECK_PRE,
                            {"usage-validation-required": (0, ans), "usage-validation-get": (0, "{}")})
    assert proc.stdout == "usage-agent-surface: decision=skip\n"
    assert calls == ["usage-validation-required --tasks-file " + TF, "usage-validation-get --tasks-file " + TF]
    d = tmp_path / "phase"
    d.mkdir()
    proc, calls = run_block(d, shell, "usage-agent-surfaces-check", CHECK_PRE.replace('"flat"', '"phase"'),
                            {"usage-validation-required": (0, ans), "usage-validation-get": (0, "{}")})
    assert proc.stdout == "usage-agent-surface: decision=skip\n"
    assert calls == ["usage-validation-required --feature feat --phase 2", "usage-validation-get --feature feat --phase 2"]


@pytest.mark.parametrize("shell", SHELLS)
def test_check_block_reuses_a_stored_agent_part_without_a_diff(tmp_path, shell):
    rec = stored(part=True, kind="not-applicable", reason="agent surface not applicable: the person confirmed x is not one")
    proc, calls = run_block(tmp_path, shell, "usage-agent-surfaces-check", CHECK_PRE,
                            {"usage-validation-required": (0, answer(usage=1)), "usage-validation-get": (0, rec)})
    assert surface_lines(proc) == ["usage-agent-surface: decision=reuse kind=not-applicable "
                                   "reason=agent surface not applicable: the person confirmed x is not one"]
    assert not any(c.startswith("usage-agent-diff") or c.startswith("detect-default-branch") for c in calls)
    # A stored skip written by anything else is not reused: the diff is called.
    d = tmp_path / "other"
    d.mkdir()
    rec = stored(part=True, kind="not-applicable", reason="no agent surface")
    proc, calls = run_block(d, shell, "usage-agent-surfaces-check", CHECK_PRE,
                            {"usage-validation-required": (0, answer(usage=1)), "usage-validation-get": (0, rec),
                             "detect-default-branch": (0, "main\n"),
                             "usage-agent-diff": (0, json.dumps({"count": 0, "files": []}))})
    assert any(c.startswith("usage-agent-diff") for c in calls)
    assert surface_lines(proc)[-1].startswith("usage-agent-surface: decision=clean")


def _git(cwd, *args):
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def _repo(path, branch="feat/run"):
    path.mkdir(parents=True)
    _git(path, "init", "-q", "-b", "main")
    for k, v in (("user.email", "t@example.com"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(path, "config", k, v)
    (path / ".gitignore").write_text(".aimi/\n.worktrees/\n", encoding="utf-8")
    (path / "a.txt").write_text("a\n", encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-q", "-m", "init")
    base = _git(path, "rev-parse", "HEAD")
    _git(path, "checkout", "-q", "-b", branch)
    (path / "b.txt").write_text("b\n", encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-q", "-m", "work")
    return base


@pytest.mark.parametrize("shell", SHELLS)
def test_check_block_diffs_each_project_against_its_branch_creation_commit(tmp_path, shell):
    ws = tmp_path / "ws"
    api_base = _repo(ws / "api")
    web_base = _repo(ws / "web")
    (ws / ".aimi").mkdir()
    diffs = {str(ws / "api"): (0, json.dumps({"count": 1, "files": [{"path": ".mcp.json", "category": "mcp-config"}]})),
             str(ws / "web"): (0, json.dumps({"count": 0, "files": []}))}
    pre = CHECK_PRE
    proc, calls = run_block(tmp_path, shell, "usage-agent-surfaces-check", pre,
                            {"usage-validation-required": (0, answer(usage=1, projects=("api", "web"))),
                             "usage-validation-get": (0, "{}"), "usage-agent-diff": diffs}, root=ws, cwd=ws)
    diff_calls = [c for c in calls if c.startswith("usage-agent-diff")]
    assert diff_calls == ["usage-agent-diff --base %s --project %s" % (api_base, ws / "api"),
                          "usage-agent-diff --base %s --project %s" % (web_base, ws / "web")]
    assert proc.stdout.splitlines() == [
        "usage-agent-diff: project=api base=%s count=1 files=api/.mcp.json" % api_base,
        "usage-agent-diff: project=web base=%s count=0 files=" % web_base,
        "usage-agent-surface: decision=touched files=api/.mcp.json reason=agent surface touched in api/.mcp.json but not declared",
    ]
    # A container run derives the directory the usage-exec lines carry, and an inline start commit wins as the base.
    cont = ws / "api" / ".worktrees"
    cont.mkdir(exist_ok=True)
    pre = CHECK_PRE.replace('USAGE_CONTAINER="false"', 'USAGE_CONTAINER="true"').replace('USAGE_START_COMMIT=""', 'USAGE_START_COMMIT="abc123"')
    d = tmp_path / "container"
    d.mkdir()
    diffs = {str(ws / "api" / ".worktrees" / "feat/run"): (0, json.dumps({"count": 0, "files": []}))}
    proc, calls = run_block(d, shell, "usage-agent-surfaces-check", pre,
                            {"usage-validation-required": (0, answer(usage=1, projects=("api",))),
                             "usage-validation-get": (0, "{}"), "usage-agent-diff": diffs}, root=ws, cwd=ws)
    assert [c for c in calls if c.startswith("usage-agent-diff")] == [
        "usage-agent-diff --base abc123 --project %s" % (ws / "api" / ".worktrees" / "feat/run")]
    assert surface_lines(proc) == ["usage-agent-surface: decision=clean files= reason=no agent-facing file in the diff"]


@pytest.mark.parametrize("shell", SHELLS)
def test_check_block_falls_back_to_the_default_branch_and_reports_no_base(tmp_path, shell):
    ws = tmp_path / "ws"
    _repo(ws / "api", branch="other")  # the run branch "feat/run" has no reflog here
    (ws / ".aimi").mkdir()
    ans = {"usage-validation-required": (0, answer(usage=1, projects=("api",))), "usage-validation-get": (0, "{}")}
    ok = (0, json.dumps({"count": 0, "files": []}))
    proc, calls = run_block(tmp_path, shell, "usage-agent-surfaces-check", CHECK_PRE,
                            dict(ans, **{"detect-default-branch": (0, "main\n"), "usage-agent-diff": ok}), root=ws, cwd=ws)
    assert "detect-default-branch --project %s" % (ws / "api") in calls
    assert proc.stdout.splitlines()[0] == "usage-agent-diff: project=api base=main count=0 files="
    d = tmp_path / "nobase"
    d.mkdir()
    proc, calls = run_block(d, shell, "usage-agent-surfaces-check", CHECK_PRE,
                            dict(ans, **{"detect-default-branch": (1, ""), "usage-agent-diff": ok}), root=ws, cwd=ws)
    assert surface_lines(proc) == ["usage-agent-surface: decision=unable files= reason=project api: no base ref could be resolved"]
    assert not any(c.startswith("usage-agent-diff") for c in calls)


@pytest.mark.parametrize("shell", SHELLS)
def test_check_block_a_refused_diff_is_unable_to_evaluate(tmp_path, shell):
    ws = tmp_path / "ws"
    base = _repo(ws / "api")
    (ws / ".aimi").mkdir()
    proc, calls = run_block(tmp_path, shell, "usage-agent-surfaces-check", CHECK_PRE,
                            {"usage-validation-required": (0, answer(usage=1, projects=("api",))),
                             "usage-validation-get": (0, "{}"), "usage-agent-diff": (1, "")}, root=ws, cwd=ws)
    assert surface_lines(proc) == ["usage-agent-surface: decision=unable files= reason=project api: usage-agent-diff refused base %s" % base]
    d = tmp_path / "noanswer"
    d.mkdir()
    proc, _ = run_block(d, shell, "usage-agent-surfaces-check", CHECK_PRE,
                        {"usage-validation-required": (1, ""), "usage-validation-get": (0, "{}")}, root=ws, cwd=ws)
    assert surface_lines(proc) == ["usage-agent-surface: decision=unable files= reason=usage-validation-required gave no readable answer"]


@pytest.mark.parametrize("shell", SHELLS)
def test_check_block_against_the_real_verb_lists_a_touched_tool_file(tmp_path, shell):
    ws = tmp_path / "ws"
    base = _repo(ws)
    (ws / ".mcp.json").write_text('{"mcpServers": {}}\n', encoding="utf-8")
    _git(ws, "add", ".mcp.json")
    _git(ws, "commit", "-q", "-m", "tools")
    (ws / ".aimi").mkdir(exist_ok=True)
    proc, calls = run_block(tmp_path, shell, "usage-agent-surfaces-check", CHECK_PRE,
                            {"usage-validation-required": (0, answer(usage=1)), "usage-validation-get": (0, "{}")},
                            real_verbs=("usage-agent-diff",), root=ws, cwd=ws)
    assert proc.stdout.splitlines() == [
        "usage-agent-diff: project=. base=%s count=1 files=.mcp.json" % base,
        "usage-agent-surface: decision=touched files=.mcp.json reason=agent surface touched in .mcp.json but not declared",
    ]


# --- record --------------------------------------------------------------------


def record_pre(mode, kind, reason):
    return ('USAGE_RECORD_MODE="%s"\nRUN_TASKS_FILE="%s"\nUSAGE_FEATURE="feat"\nUSAGE_PHASE_ID="2.1"\n'
            'USAGE_SURFACE_KIND="%s"\nUSAGE_SURFACE_REASON=$(cat <<\'E1\'\n%s\nE1\n)\n' % (mode, TF, kind, reason))


def combined(status, kind=None, reason=""):
    return json.dumps({"status": "recorded", "record": {"status": status, "kind": kind, "reason": reason}})


@pytest.mark.parametrize("shell", SHELLS)
def test_record_block_writes_the_agent_part_in_both_scopes(tmp_path, shell):
    reason = "agent surface declared by the person, not in the plan: an MCP server $x"
    answers = {"usage-validation-record": (0, "{}"), "roadmap-record-usage-validation": (0, "{}"),
               "usage-validation-get": (0, combined("passed"))}
    proc, calls = run_block(tmp_path, shell, "usage-agent-surfaces-record", record_pre("flat", "unable-to-evaluate", reason), answers)
    assert calls == ["usage-validation-record --tasks-file %s --validator agent-consumer --status skipped "
                     "--kind unable-to-evaluate --reason %s" % (TF, reason),
                     "usage-validation-get --tasks-file " + TF]
    d = tmp_path / "phase"
    d.mkdir()
    proc, calls = run_block(d, shell, "usage-agent-surfaces-record", record_pre("phase", "not-applicable", "agent surface not applicable: x"), answers)
    assert calls == ["roadmap-record-usage-validation --feature feat --phase 2.1 --validator agent-consumer --status skipped "
                     "--kind not-applicable --reason agent surface not applicable: x",
                     "usage-validation-get --feature feat --phase 2.1"]
    assert not any(c.startswith("usage-validation-record") for c in calls)


@pytest.mark.parametrize("shell", SHELLS)
def test_record_block_prints_the_combined_skip_line_and_a_refused_write(tmp_path, shell):
    rec = {"usage-validation-record": (0, "{}")}
    proc, _ = run_block(tmp_path, shell, "usage-agent-surfaces-record", record_pre("flat", "not-applicable", "agent surface x"),
                        dict(rec, **{"usage-validation-get": (0, combined("skipped", "unable-to-evaluate", "usage: u; agent-consumer: agent surface x"))}))
    assert proc.stdout == "usage-validation: skipped (unable-to-evaluate) — usage: u; agent-consumer: agent surface x\n"
    for status in ("passed", "failing"):
        d = tmp_path / status
        d.mkdir()
        proc, _ = run_block(d, shell, "usage-agent-surfaces-record", record_pre("flat", "not-applicable", "agent surface x"),
                            dict(rec, **{"usage-validation-get": (0, combined(status))}))
        assert proc.stdout == "" and proc.returncode == 0
    d = tmp_path / "refused"
    d.mkdir()
    proc, calls = run_block(d, shell, "usage-agent-surfaces-record", record_pre("flat", "not-applicable", "agent surface x"),
                            {"usage-validation-record": (1, ""), "usage-validation-get": (0, combined("skipped", "x", "y"))})
    assert proc.stdout == "usage-agent-surface: tooling-failed\n" and proc.returncode == 0
    assert len(calls) == 1  # nothing is read or printed after a refused write


# --- reachability --------------------------------------------------------------


def env_run(tmp_path, shell, ans, recipes=None):
    f = tmp_path / "saved.json"
    f.write_text(ans, encoding="utf-8")
    answers = {"usage-recipe-get": {p: (0, json.dumps(r)) for p, r in (recipes or {}).items()} or (1, "")}
    if recipes:
        answers["usage-recipe-get"]["__none__"] = (1, "")
    return run_block(tmp_path, shell, "usage-agent-env", 'USAGE_ANSWER_FILE="%s"\n' % f, answers)


@pytest.mark.parametrize("shell", SHELLS)
def test_env_block_names_the_sections_for_each_part_mix(tmp_path, shell):
    # usage required with charters: the whole Environment, whatever the agent part holds.
    proc, calls = env_run(tmp_path, shell, answer(usage=2, agent=1))
    assert proc.stdout.splitlines() == ["usage-agent-parts: usage=2 agent-consumer=1 usage-required=true", "usage-agent-env: sections=all"]
    assert calls == []
    # agent only, the agent project records a serve: the serve half, naming the project.
    d = tmp_path / "serve"
    d.mkdir()
    ans = answer(usage=0, agent=1, projects=("api",))
    ans = json.loads(ans)
    ans["charters"][0]["project"] = "api"
    proc, calls = env_run(d, shell, json.dumps(ans), {"api": {"status": "recorded", "recipe": {"serve": "npm start"}}})
    assert proc.stdout.splitlines() == ["usage-agent-parts: usage=0 agent-consumer=1 usage-required=false",
                                        "usage-agent-env: sections=serve", "usage-agent-env-project: api"]
    assert calls == ["usage-recipe-get --project api"]
    # agent only, no serve recorded (or no recipe at all): none.
    d = tmp_path / "none"
    d.mkdir()
    proc, _ = env_run(d, shell, json.dumps(ans), {"api": {"status": "recorded", "recipe": {"agentChannel": {"transport": "stdio"}}}})
    assert proc.stdout.splitlines()[-1] == "usage-agent-env: sections=none"
    d = tmp_path / "norecipe"
    d.mkdir()
    proc, _ = env_run(d, shell, json.dumps(ans))
    assert proc.stdout.splitlines()[-1] == "usage-agent-env: sections=none"
    # a usage part that is not required (skipped) with charters 0 never reads as all.
    d = tmp_path / "usageoff"
    d.mkdir()
    proc, _ = env_run(d, shell, answer(usage=0, agent=1))
    assert "usage-required=false" in proc.stdout and "sections=all" not in proc.stdout


# --- agent-only answer ---------------------------------------------------------


def only_run(tmp_path, shell, ans, env="ready", reason=""):
    f = tmp_path / "saved.json"
    f.write_text(ans, encoding="utf-8")
    pre = 'USAGE_ANSWER_FILE="%s"\nUSAGE_ENV_OUTCOME="%s"\nUSAGE_ENV_REASON="%s"\n' % (f, env, reason)
    proc, calls = run_block(tmp_path, shell, "usage-agent-only-answer", pre, {})
    path = [l.split(": ", 1)[1] for l in proc.stdout.splitlines() if l.startswith("usage-agent-only-answer: /")]
    return proc, (json.loads(Path(path[0]).read_text()) if path else None), path


@pytest.mark.parametrize("shell", SHELLS)
def test_agent_only_answer_keeps_agent_charters_and_records_the_usage_skip(tmp_path, shell):
    ans = json.loads(answer(usage=2, agent=1))
    ans["validators"]["usage"].update({"required": False, "skipKind": "not-applicable", "reason": "no usage surface"})
    proc, copy, path = only_run(tmp_path, shell, json.dumps(ans))
    assert proc.returncode == 0 and len(path) == 1 and Path(path[0]).parent == tmp_path / ".aimi"
    assert Path(path[0]).name.startswith("usage-required-agent-")
    assert [c["id"] for c in copy["charters"]] == ["AG-US-000"]
    assert copy["validators"]["usage"] == {"required": False, "charters": 0, "skipKind": "not-applicable", "reason": "no usage surface"}
    assert copy["validators"]["agent-consumer"] == ans["validators"]["agent-consumer"]
    assert copy["projects"] == ans["projects"] and copy["members"] == ans["members"]
    # The Environment failed: the usage part is unable-to-evaluate with the environment reason.
    d = tmp_path / "env"
    d.mkdir()
    proc, copy, _ = only_run(d, shell, answer(usage=2, agent=1), env="unable-to-evaluate", reason="bring-up: busy")
    assert copy["validators"]["usage"] == {"required": False, "charters": 0, "skipKind": "unable-to-evaluate",
                                           "reason": "environment: bring-up: busy"}
    d = tmp_path / "env2"
    d.mkdir()
    _, copy, _ = only_run(d, shell, answer(usage=2, agent=1), env="tooling-failed")
    assert copy["validators"]["usage"]["reason"] == "environment: tooling-failed"
    d = tmp_path / "bad"
    d.mkdir()
    proc, copy, path = only_run(d, shell, "not json")
    assert proc.returncode == 1 and proc.stdout == "usage-agent-only-answer: tooling-failed\n" and path == []


# --- text and wiring -----------------------------------------------------------


def _size_budget(relpath):
    """The step's byte budget from command-size-baseline.txt, 16384 when it has no line."""
    baseline = ROOT / "scripts" / "command-size-baseline.txt"
    for line in baseline.read_text(encoding="utf-8").splitlines():
        fields = line.split("\t")
        if len(fields) >= 2 and fields[0] == relpath:
            return int(fields[1].split("#")[0].strip())
    return 16384


def test_agent_surfaces_text_question_and_agent_mode_line():
    lines = TEXT.splitlines()
    assert lines[0] == "# Execute: Usage Validation Agent Surfaces"
    assert "> Loaded by `commands/execute.md` when its `Applies when:` condition holds." in TEXT
    assert "Artifact Language Rule" in lines[3] and "user-communication.md" in lines[3]
    assert len(TEXT.encode("utf-8")) <= _size_budget("references/execute/usage-validation-agent-surfaces.md")
    for needle in ("Use **AskUserQuestion**", "```choice", "A — Not an agent tool (Recommended)", "B — It is an agent tool",
                   "a decline or silence is A", "`not-applicable`", "Other — Type what the tool is", "sanitization.md` Base Rules",
                   "agent surface declared by the person, not in the plan: <answer>",
                   "agent-mode: agent-surface auto-recorded unable-to-evaluate",
                   "agent surface touched in <files> but not declared", "ask nothing",
                   "--validator agent-consumer --status skipped --kind <k> --reason <r>",
                   "tooling-failed", "`disabled-by-operator`", "usage-agent-diff", "Step 5 and Write Handoff"):
        assert needle in TEXT, needle
    cat_line = ('AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || '
                'cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)')
    blocks = re.findall(r"```bash\n(.*?)```", TEXT, re.S)
    assert len(blocks) == 4
    for block in blocks:
        assert block.splitlines()[0] == cat_line
        assert re.search(r"jq [^|\n]*\.json", block) is None
    # Every flag a block passes to a verb is one the CLI help lists, and the file is written from a variable.
    help_text = subprocess.run(["bash", str(CLI), "help"], capture_output=True, text=True, timeout=60).stdout
    for verb in ("usage-agent-diff", "usage-validation-record", "roadmap-record-usage-validation", "usage-validation-get",
                 "usage-validation-required"):
        used = set()
        for line in TEXT.splitlines():
            if verb in line and '"$AIMI_CLI"' in line:
                used |= set(re.findall(r"--[a-z][a-z-]*", line))
        listed = [l for l in help_text.splitlines() if l.startswith("    " + verb + " ")]
        if used:
            assert used <= set(re.findall(r"--[a-z][a-z-]*", listed[0])), verb
    only = extract_block("usage-agent-only-answer")
    assert 'printf \'%s\\n\' "$USAGE_ONLY" > "$USAGE_ONLY_FILE"' in only and "jq" in only
    assert re.search(r"jq[^\n]*<", only) is None and re.search(r"jq[^\n]*> *\"", only) is None


def test_agent_surfaces_router_entry_rows_and_measure_row():
    assert ROUTER.count("references/execute/usage-validation-agent-surfaces.md in full") == 1
    consumer = ROUTER.index("## Usage Validation Agent Consumer")
    entry = ROUTER.index("## Usage Validation Agent Surfaces")
    audit = ROUTER.index("## Open Audit Findings")
    assert consumer < entry < audit
    body = ROUTER[entry:audit]
    assert "Applies when:" in body and "PHASE_MODE" in body and "SPAWNED_SPLIT_TASK=phase-split-sub-orchestrator" in body
    rows = {l.split("|")[1].strip(): l.split("|") for l in ROUTER.splitlines()
            if l.startswith("| flat-split-child") or l.startswith("| phase-split-sub-orchestrator")}
    assert "Usage Validation Agent Surfaces" in rows["flat-split-child"][3]
    assert "Usage Validation Agent Surfaces" not in rows["flat-split-child"][4]
    assert "Usage Validation Agent Surfaces" in rows["phase-split-sub-orchestrator"][4]
    assert "Usage Validation Agent Surfaces" not in rows["phase-split-sub-orchestrator"][3]
    assert "usage-validation-agent-surfaces.md" in execute_text.execute_text()
    src = (ROOT / "scripts" / "tests" / "measure_execute_reads.py").read_text(encoding="utf-8")
    assert src.count('"usage-validation-agent-surfaces.md": FLAT,') == 1
    assert src.count('"usage-validation-loop.md": FLAT,') == 1
    # The callers name the entry and never its file, and keep four bash blocks each.
    for name in ("step-4-usage-validation.md", "phase-completion-usage-validation.md"):
        caller = (ROOT / "commands" / "references" / "execute" / name).read_text(encoding="utf-8")
        assert "usage-validation-agent-surfaces.md" not in caller and "Usage Validation Agent Surfaces" in caller
        assert len(re.findall(r"```bash\n", caller)) == 4
