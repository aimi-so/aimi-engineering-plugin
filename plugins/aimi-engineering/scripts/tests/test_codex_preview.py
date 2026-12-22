"""Exercise the preview workflow using temporary projects and a local model stub."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import codex_progress
import story_merge


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AIMI_HOST", "codex")
    monkeypatch.setenv("AIMI_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.delenv("AIMI_USAGE_VALIDATION", raising=False)
    tasks = tmp_path / ".aimi" / "tasks"
    tasks.mkdir(parents=True)
    return tasks


def story(number, project=".", deps=()):
    return {"id": f"US-{number:03}", "title": f"Test {number}", "project": project,
            "status": "completed", "dependsOn": list(deps),
            "verification": {"strategy": "test", "status": "passed"}}


def save(path, doc):
    path.write_text(json.dumps(doc), encoding="utf-8")


def test_read_only_config_and_local_pointer(project, monkeypatch):
    installed = project.parent.parent / "installed"
    installed.mkdir()
    for source in SCRIPTS.glob("*.py"):
        (installed / source.name).symlink_to(source)
    monkeypatch.setattr(codex_progress, "CLI", Path(shutil.copy(codex_progress.CLI, installed)))
    config = project.parent.parent / "config"
    config.mkdir()
    (config / "cli-path").write_text("other host")
    config.chmod(0o500)
    path = project / "preview-tasks.json"
    save(path, {"schemaVersion": "3.3", "metadata": {"branchName": "feat/preview"},
                "userStories": [story(1)]})
    assert codex_progress.query("init-session", "--file", path)["branch"] == "feat/preview"
    config.chmod(0o700)
    assert (config / "cli-path").read_text() == "other host"
    assert Path((project.parent / "cli-path").read_text().strip()) == codex_progress.CLI
    assert Path((project.parent / "current-tasks").read_text().strip()) == path


def test_inherit_and_private_model_without_profile_catalog(project, monkeypatch):
    config = Path(os.environ["AIMI_CONFIG_DIR"])
    config.mkdir()
    model_file = config / "models.json"
    save(model_file, {"schemaVersion": "2.0", "categories": {"codex": {
        "workflow": "private-model", "efforts": {"workflow": "high"}}}})
    original = model_file.read_bytes()
    stub = config / "codex"
    stub.write_text("#!/bin/sh\necho 'Read-only file system' >&2\nexit 1\n")
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", str(config) + os.pathsep + os.environ["PATH"])
    args = [sys.executable, str(SCRIPTS / "codex-agent.py"), "workflow", ".", "--dispatch-plan"]
    for flags, requested in [([], {"model": "private-model", "reasoning_effort": "high"}),
                             (["--inherit"], {})]:
        result = subprocess.run(args + flags, capture_output=True, text=True, check=True)
        assert json.loads(result.stdout)["spawn_args"] == {"fork_turns": "none", **requested}
        assert "Read-only file system" not in result.stderr
    assert model_file.read_bytes() == original


def test_preview_split_and_validation(project):
    stories = [story(1, "backend"), story(2, "backend", ["US-001"]),
               story(3, "frontend", ["US-001"]), story(4, "frontend", ["US-002", "US-003"])]
    staging = project.parent / "staging"
    staging.mkdir()
    story_merge.write_project_split(stories, str(project / "preview-tasks.json"),
                                    str(staging), [], False, [], r"^[a-z0-9/-]+$")
    backend, frontend = sorted(project.glob("*-tasks.json"))
    for path in (backend, frontend):
        pending = json.loads(path.read_text())
        for item in pending["userStories"]:
            item["status"] = "pending"
        save(path, pending)
    detection = codex_progress.query("split-detect")
    assert detection["mode"] == "project-split"
    members = {m["project"]: m for m in detection["members"]}
    assert members["backend"]["after"] == []
    assert members["frontend"]["after"] == [str(backend)]
    for path in (backend, frontend):
        done = json.loads(path.read_text())
        for item in done["userStories"]:
            item["status"] = "completed"
        save(path, done)
    doc = json.loads(frontend.read_text())
    assert doc["metadata"]["splitGroup"]["after"] == [str(backend)]
    assert doc["userStories"][1]["dependsOn"] == ["US-003"]
    doc["metadata"]["usageSurfaces"] = [{"kind": "web", "url": "/preview", "stories": ["US-003"]}]
    save(frontend, doc)
    codex_progress.query("usage-recipe-record", "--project", "frontend", "--serve", "npm run dev",
                         "--ready", "/")
    summary = codex_progress.summarize(backend)
    assert summary["implementation"] == {"completed": 4}
    assert summary["verification"] == {"passed": 4}
    assert summary["projects"][1]["usage"]["status"] == "pending"
    assert summary["overall"] == "unconfirmed"
    for status, expected in [("failing", "failed"), ("passed", "passed")]:
        doc["metadata"]["usageValidation"] = {"status": status, "rounds": 1}
        save(frontend, doc)
        assert codex_progress.summarize(frontend)["overall"] == expected
    assert not (project.parent / "current-tasks").exists()


def test_story_verdicts(project):
    path = project / "preview-tasks.json"
    save(path, {"metadata": {}, "userStories": [story(1)]})
    for verdict, extra, result in [("failed", [], "failed"),
                                   ("skipped", ["--reason", "no browser"], "with-skips"),
                                   ("passed", [], "passed")]:
        codex_progress.query("set-verification", "US-001", verdict, *extra, "--tasks-file", path)
        report = codex_progress.summarize(path)
        assert report["overall"] == result
        assert report["projects"][0]["stories"][0]["reason"] == (extra[-1] if extra else None)


def test_missing_verdict_or_sibling_never_confirms_success(project):
    path = project / "preview-tasks.json"
    doc = {"metadata": {}, "userStories": [story(1)]}
    del doc["userStories"][0]["verification"]
    save(path, doc)
    assert codex_progress.summarize(path)["overall"] == "unconfirmed"
    doc["metadata"]["splitGroup"] = {"total": 2, "siblings": ["missing-tasks.json"]}
    save(path, doc)
    with pytest.raises((OSError, subprocess.CalledProcessError)):
        codex_progress.summarize(path)


def test_runtime_scopes_authorization_to_conversation():
    runtime = " ".join((SCRIPTS.parent / "skills/aimi-workflow/SKILL.md").read_text().split())
    for rule in ("ask once for this conversation", "Reuse that decision across skills",
                 "Never persist authorization", "including nested calls", "host requirement"):
        assert rule in runtime


@pytest.mark.parametrize("result, expected", [
    ({}, "pending"),
    ({"status": "skipped", "reason": "blocked"}, "skipped"),
    ({"status": "failing"}, "failing"),
    ({"status": "passed"}, "passed"),
])
def test_required_validator_cannot_be_hidden_by_another_pass(result, expected):
    rules = {"usage": {"required": True}, "agent-consumer": {"required": True}}
    parts = {"usage": {"status": "passed"}, "agent-consumer": result}
    summary = codex_progress.validation_summary({"status": "passed", "validators": parts}, rules)
    assert summary["status"] == expected
    assert summary["validators"]["agent-consumer"]["reason"] == result.get("reason")

def test_only_non_applicable_checks_can_be_excluded_from_success():
    rules = {"usage": {"required": True}, "agent-consumer": {"required": False}}
    parts = {"usage": {"status": "passed"},
             "agent-consumer": {"status": "skipped", "kind": "not-applicable", "reason": "API handled separately"}}
    record = {"status": "passed", "validators": parts}
    report = codex_progress.validation_summary(record, rules)
    assert report["status"] == "passed"
    assert report["validators"]["agent-consumer"]["status"] == "not-applicable"
    rules["agent-consumer"]["required"] = True
    assert codex_progress.validation_summary(record, rules)["status"] == "skipped"


def test_phase_uses_shared_roadmap_verdict(project):
    phase = project / "preview" / "phase-1-core"
    phase.mkdir(parents=True)
    save(phase.parent / "roadmap.json", {"feature": "preview", "phases": [{
        "id": 1, "name": "Core", "slug": "core", "dir": phase.name, "status": "in_progress",
        "usageValidation": {"status": "failing", "reason": "pending issue", "rounds": 1},
    }]})
    path = phase / "preview-phase-1-tasks.json"
    save(path, {"metadata": {"phase": {"id": 1, "dir": phase.name},
                             "roadmapPath": ".aimi/tasks/preview/roadmap.json"},
                "userStories": [story(1)]})
    report = codex_progress.summarize(path)
    assert report["overall"] == "failed"
    assert report["projects"][0]["usage"]["scope"] == "phase"


def test_legacy_pair_includes_unfinished_frontend(project):
    backend = project / "preview-backend-tasks.json"
    frontend = project / "preview-frontend-tasks.json"
    save(backend, {"metadata": {}, "userStories": [story(1)]})
    pending = story(2)
    pending["verification"]["status"] = "pending"
    save(frontend, {"metadata": {}, "userStories": [pending]})
    report = codex_progress.summarize(backend)
    assert report["implementation"] == {"completed": 2}
    assert report["overall"] == "unconfirmed"
