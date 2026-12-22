"""Replay native story failures and external-worktree probes without inference."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


SCRIPTS = Path(__file__).resolve().parents[1]


@pytest.fixture
def story(tmp_path):
    root = tmp_path / "original"
    tasks = root / ".aimi/tasks/phase/tasks.json"
    tasks.parent.mkdir(parents=True)
    tasks.write_text(json.dumps({
        "schemaVersion": "3.3",
        "metadata": {"prototypePaths": [".aimi/sources/demo.html"]},
        "userStories": [{"id": "US-001", "title": "External", "status": "in_progress",
                         "implementation": {"verify": "test -f only-in-story"}}],
    }))
    repo = root / "frontend"
    repo.mkdir()
    git = ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=t@example.invalid"]
    subprocess.run(git + ["init", "-q"], check=True)
    subprocess.run(git + ["commit", "--allow-empty", "-qm", "base"], check=True)
    work = tmp_path / "external worktree"
    subprocess.run(git + ["worktree", "add", "--detach", "-q", str(work)], check=True)
    return root, tasks, work


def cli(story, verb, host="codex"):
    root, tasks, work = story
    return subprocess.run(
        ["bash", str(SCRIPTS / "aimi-cli.sh"), verb, "US-001", "--tasks-file", str(tasks)],
        cwd=work, capture_output=True, text=True,
        env=dict(os.environ, HOME=str(root.parent), AIMI_ROOT=str(root), AIMI_HOST=host),
    )


def test_external_worktree_uses_original_context_and_local_probe(story):
    root, tasks, work = story
    before = tasks.read_bytes()
    result = cli(story, "get-story-context")
    assert result.returncode == 0, result.stderr
    context = json.loads(result.stdout)
    assert context["story"]["id"] == "US-001"
    assert context["metadata"]["prototypePaths"] == [".aimi/sources/demo.html"]
    (work / "only-in-story").touch()
    result = cli(story, "verify-probe")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)[0]["exit"] == 0
    assert tasks.read_bytes() == before
    assert not (work / ".aimi").exists()
    assert cli(story, "get-story-context", host="").returncode != 0


def test_external_worktree_refuses_escaped_task_pointer(story):
    root, tasks, work = story
    other = work / "other.json"
    other.write_bytes(tasks.read_bytes())
    link = tasks.parent / "alias.json"
    link.symlink_to(other)
    for path in (other, link):
        result = cli((root, path, work), "verify-probe")
        assert result.returncode != 0
        assert "AIMI_ROOT/.aimi/tasks" in result.stderr


@pytest.mark.parametrize("payload,count,flags,expected", [
    ({"status": "failed", "failureCause": "Not implemented."}, 0, [], "followup_task"),
    ({"status": "failed", "verify": {"preExit": 0, "discriminating": 0}}, 1, [], "followup_task"),
    ({"status": "failed"}, 2, [], "escalate"),
    ({"status": "failed"}, 0, ["--blocker", "permission denied"], "blocked"),
    ({"status": "failed", "verify": {"exit": 1}}, 0, [], "blocked"),
    ({"status": "skipped"}, 0, [], "gate"),
    ({"status": "ok", "commit": None}, 0, [], "followup_task"),
    ({"status": "failed", "commit": "abc"}, 0, [], "verify-commit"),
    ({}, 0, [], "inspect"),
])
def test_native_story_decision(story, payload, count, flags, expected):
    _, _, work = story
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=work, text=True).strip()
    (work / "partial").write_text("keep")
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "codex-story.py"), str(work),
         "--initial-head", head, "--resumes", str(count), *flags],
        input=json.dumps(payload), capture_output=True, text=True, check=True,
    )
    assert json.loads(result.stdout) == {
        "action": expected, "dirty": True, "head": head, "resumes": count,
    }
    assert (work / "partial").read_text() == "keep"


def test_visual_preflight_reports_names_only(story):
    root, _, work = story
    project = root / "frontend"
    (project / ".dev.vars").write_text("private fixture")
    (project / ".env").touch()
    (work / ".env").touch()
    guide = (SCRIPTS.parent / "skills/aimi-workflow/story-recovery.md").read_text()
    script = guide.split("```bash\n")[1].split("```")[0]
    output = subprocess.check_output(
        ["bash", "-eu", "-c", script],
        env=dict(os.environ, PROJECT_PATH=str(project), PHASE_PROJECT_PATH=str(work)), text=True,
    )
    assert output.strip() == "Missing local configuration in phase worktree: .dev.vars"
    assert not (work / ".dev.vars").exists()


def test_verify_creates_accepts_only_owned_codex_checkout(story, monkeypatch):
    root, tasks, work = story
    home = root.parent / ".codex"
    repo = root / "frontend"
    checkout = home / "worktrees" / "phase33" / repo.name
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-qb", "phase33", str(checkout)],
                   check=True)
    (checkout / "unique.txt").write_text("phase only")
    subprocess.run(["git", "-C", str(checkout), "add", "unique.txt"], check=True)
    (tasks.parent / "roadmap.json").write_text(json.dumps({
        "roadmapVersion": "2.0", "phases": [{"id": 3.3, "creates": [{"identity": "unique.txt"}]}],
    }))
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.setenv("AIMI_HOST", "codex")

    def verify(path):
        return subprocess.run(["bash", str(SCRIPTS / "aimi-cli.sh"), "verify-creates",
                               "--feature", "phase", "--phase", "3.3", "--dir", str(path)],
                              cwd=root, text=True, capture_output=True)

    result = verify(checkout)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)[0]["status"] == "verified"
    fake = home / "worktrees" / "other" / repo.name
    fake.mkdir(parents=True)
    (fake / ".git").write_bytes((checkout / ".git").read_bytes())
    for outside in (fake, work, checkout / ".git"):
        assert verify(outside).returncode != 0
    monkeypatch.delenv("AIMI_HOST")
    assert verify(checkout).returncode != 0
