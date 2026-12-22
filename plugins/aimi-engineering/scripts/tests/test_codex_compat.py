"""Exercise the Codex model bridge, runner and hook adapter without inference."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


SCRIPTS = Path(__file__).resolve().parents[1]
HOOK = SCRIPTS.parent / "hooks" / "codex-pre-tool.py"
CATEGORIES = ("research", "review", "design", "workflow", "executor")


@pytest.fixture
def codex_env(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    executable = bin_dir / "codex"
    executable.write_text(
        f"#!{sys.executable}\n"
        """import json
import os
import sys

if sys.argv[1] == "exec":
    print(json.dumps({"args": sys.argv[2:], "prompt": sys.stdin.read()}))
    sys.exit(0)

assert sys.argv[1:] == ["app-server"]
if os.environ.get("CODEX_HOME") == "/read-only-profile":
    print("Error: Read-only file system (os error 30)", file=sys.stderr)
    sys.exit(1)
for line in sys.stdin:
    req = json.loads(line)
    if req["method"] == "initialized":
        continue
    result = {}
    if req["method"] == "model/list":
        second = req["params"].get("cursor") == "page-two"
        result = {
            "nextCursor": None if second else "page-two",
            "data": [{
                "model": "codex-second" if second else "codex-first",
                "supportedReasoningEfforts": [{"reasoningEffort": "high"}],
            }],
        }
    print(json.dumps({"id": req["id"], "result": result}), flush=True)
""",
        encoding="utf-8",
    )
    executable.chmod(0o755)
    return dict(
        os.environ,
        PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        AIMI_HOST="codex",
        AIMI_CONFIG_DIR=str(tmp_path),
    )


def cli(env, *args):
    return subprocess.run(
        ["bash", str(SCRIPTS / "aimi-cli.sh"), *args],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )


def test_model_setup_and_agent_use_the_codex_table(tmp_path, codex_env):
    path = tmp_path / "models.json"
    other_hosts = {"claudeCode": {"research": "haiku"}, "opencode": {"review": "inherit"}}
    path.write_text(json.dumps({"schemaVersion": "2.0", "categories": other_hosts}))
    assert json.loads(cli(codex_env, "list-models").stdout) == ["codex-first", "codex-second"]
    efforts = cli(codex_env, "effort-options", "--model", "codex-second")
    assert json.loads(efforts.stdout) == ["high"]

    flags = [argument for category in CATEGORIES for argument in (
        "--" + category, "codex-second" if category == "research" else "inherit",
    )]
    cli(codex_env, "detect-models", *flags, "--research-effort", "high")
    saved = json.loads(path.read_text())["categories"]
    assert {host: saved[host] for host in other_hosts} == other_hosts
    assert saved["codex"]["research"] == "codex-second"
    assert saved["codex"]["efforts"] == {"research": "high"}

    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "codex-agent.py"), "research", str(tmp_path), "--exec"],
        input="Read the fixture.",
        env=codex_env,
        capture_output=True,
        text=True,
        check=True,
    )
    request = json.loads(result.stdout)
    assert request["args"] == [
            "--ephemeral", "--sandbox", "read-only", "--model", "codex-second",
            "-c", 'model_reasoning_effort="high"', "-",
    ]
    assert request["prompt"].endswith("Assigned task:\nRead the fixture.")


def test_patch_guard_covers_each_file(tmp_path, monkeypatch):
    monkeypatch.delenv("AIMI_RUNTIME_STATE_GUARD", raising=False)
    (tmp_path / ".aimi" / "reviews").mkdir(parents=True)
    event = {
        "tool_name": "apply_patch",
        "cwd": str(tmp_path),
        "tool_input": {"command": (
            "*** Begin Patch\n"
            "*** Add File: benign.txt\n+ok\n"
            "*** Add File: .aimi/reviews/phase-1.md\n+blocked\n"
            "*** End Patch"
        )},
    }
    result = subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        check=True,
    )
    decision = json.loads(result.stdout)["hookSpecificOutput"]
    assert decision["permissionDecision"] == "deny"
    assert "write-review" in decision["permissionDecisionReason"]


def test_model_writes_preserve_both_hosts_when_run_concurrently(tmp_path, codex_env):
    flags = [argument for category in CATEGORIES for argument in (
        "--" + category, "inherit",
    )]
    args = ["bash", str(SCRIPTS / "aimi-cli.sh"), "detect-models", *flags]
    claude_env = dict(codex_env, AIMI_HOST="", CLAUDECODE="1")
    with subprocess.Popen(args, env=claude_env, stdout=subprocess.DEVNULL) as claude:
        cli(codex_env, "detect-models", *flags)
        assert claude.wait(timeout=30) == 0
    config = json.loads((tmp_path / "models.json").read_text())
    assert set(config["categories"]) == {"claudeCode", "codex"}


def test_codex_context_hint_uses_latest_transcript_usage(tmp_path):
    transcript = tmp_path / "rollout.jsonl"
    transcript.write_text("\n".join(
        json.dumps({
            "type": "event_msg",
            "payload": {"type": "token_count", "info": {"last_token_usage": {
                "total_tokens": tokens,
            }}},
        })
        for tokens in (1000, 120000)
    ))
    result = subprocess.run(
        [sys.executable, str(HOOK.with_name("codex-prompt.py"))],
        input=json.dumps({
            "prompt": "$aimi-engineering:aimi-workflow execute",
            "transcript_path": str(transcript),
        }),
        env=dict(os.environ, AIMI_CONTEXT_GUARD="", AIMI_CONTEXT_HINT_TOKENS="100000"),
        capture_output=True,
        text=True,
        check=True,
    )
    assert "120k" in json.loads(result.stdout)["systemMessage"]


def test_picker_recovers_from_read_only_codex_profile(codex_env):
    env = dict(codex_env, CODEX_HOME="/read-only-profile")
    result = cli(env, "list-models")
    assert json.loads(result.stdout) == ["codex-first", "codex-second"]
    assert "bundled Codex model catalog" in result.stderr
    efforts = cli(env, "effort-options", "--model", "codex-second")
    assert json.loads(efforts.stdout) == ["high"]


def run_worker(env, path, role, *flags, task="fixture"):
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "codex-agent.py"), role, str(path), *flags],
        env=env, input=task, text=True, capture_output=True,
    )


def test_native_spawn_settings_and_explicit_mode(tmp_path, codex_env):
    (tmp_path / "models.json").write_text(json.dumps({
        "schemaVersion": "2.0", "categories": {"codex": {
            "workflow": "codex-first", "executor": "codex-second",
            "efforts": {"executor": "high"},
        }},
    }))
    for role in CATEGORIES:
        result = run_worker(codex_env, tmp_path, role, "--dispatch-plan")
        assert result.returncode == 0, result.stderr
        model = {"workflow": "codex-first", "executor": "codex-second"}.get(role, "inherit")
        overrides = {
            "workflow": {"model": "codex-first"},
            "executor": {"model": "codex-second", "reasoning_effort": "high"},
        }
        assert json.loads(result.stdout) == {
            "category": role, "model": model, "route": "native",
            "effort": "high" if role == "executor" else "inherit",
            "workdir": str(tmp_path.resolve()),
            "spawn_args": {"fork_turns": "none", **overrides.get(role, {})},
        }
    for flags in [[], ["--exec", "--dispatch-plan"]]:
        result = run_worker(codex_env, tmp_path, "executor", *flags)
        assert result.returncode == 2
        assert not result.stdout


def test_explicit_cli_fallback_is_ephemeral(tmp_path, codex_env):
    (tmp_path / "models.json").write_text(json.dumps({
        "schemaVersion": "2.0", "categories": {"codex": {
            "executor": "codex-second", "efforts": {"executor": "high"},
        }},
    }))
    for story in ("US-001", "US-002"):
        result = run_worker(codex_env, tmp_path, "executor", "--exec", "--workspace-write", task=story)
        assert result.returncode == 0, result.stderr
        request = json.loads(result.stdout)
        assert request["args"] == [
            "--ephemeral", "--sandbox", "workspace-write", "--model", "codex-second",
            "-c", 'model_reasoning_effort="high"', "-",
        ]
        assert request["prompt"].endswith("Assigned task:\n" + story)
        assert request["prompt"].count("US-00") == 1
        assert "--dispatch-plan" in request["prompt"]


def test_unavailable_saved_model_blocks_dispatch(tmp_path, codex_env):
    (tmp_path / "models.json").write_text(json.dumps({
        "schemaVersion": "2.0", "categories": {"codex": {"executor": "missing-model"}},
    }))
    for flags in [["--exec"], ["--dispatch-plan"]]:
        result = run_worker(codex_env, tmp_path, "executor", *flags)
        assert result.returncode != 0
        assert "refusing implicit substitution" in result.stderr
        assert not result.stdout


def test_plan_preserves_interactive_decisions_and_outline_actions():
    root = SCRIPTS.parent
    runtime = (root / "skills/aimi-workflow/SKILL.md").read_text()
    plan = (root / "skills/plan/SKILL.md").read_text()
    gate = (root / "commands/references/plan/phase-3c-outline-gate.md").read_text()
    assert "**Interactive decisions**" in plan
    rules = " ".join(runtime.split("## Interactive decisions", 1)[1].split())
    for instruction in (
        "one question per call", "structured `options`", "request_user_input_async",
        '{"accepted":true}` acknowledges delivery only', "interruptible wait",
        "Never treat a timeout", "numbered choices in chat", "pending across turns",
    ):
        assert instruction in rules
    actions = gate.split("```choice edit", 1)[1].split("Options:", 1)[1].split("```", 1)[0]
    for line in actions.strip().splitlines():
        assert line.split()[0] in plan
    assert "Wait for explicit approval of the current outline before phase 3d" in plan


@pytest.mark.parametrize("name", ["review", "deepen", "next", "open-pr"])
def test_direct_codex_commands(name):
    root = SCRIPTS.parent
    manifest = json.loads((root / ".codex-plugin/plugin.json").read_text())
    directory = root / manifest["skills"] / name
    skill = (directory / "SKILL.md").read_text()
    command = (root / "commands" / f"{name}.md").read_text()
    assert skill.startswith(f"---\nname: {name}\ndescription: ")
    assert "skills/aimi-workflow/SKILL.md" in skill
    assert f"commands/{name}.md" in skill
    assert "$ARGUMENTS" in skill
    assert "--dispatch-plan" in skill
    if "disable-model-invocation: true" in command.split("---")[1]:
        assert "allow_implicit_invocation: false" in (directory / "agents/openai.yaml").read_text()
