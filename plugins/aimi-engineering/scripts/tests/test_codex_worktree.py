"""Use disposable Git repositories to exercise the Codex manager layout."""

import os
from pathlib import Path
import subprocess

import pytest


MANAGER = Path(__file__).resolve().parents[2] / "skills/git-worktree/scripts/worktree-manager.sh"


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("AIMI_HOST", "codex")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex home"))
    monkeypatch.delenv("AIMI_CODEX_WORKTREE_ROOT", raising=False)
    root = tmp_path / "project" / "frontend"
    root.mkdir(parents=True)
    (root.parent / ".aimi").mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "test@example.invalid")
    git(root, "config", "user.name", "Test")
    (root / ".gitignore").write_text(".worktrees\n.env\n.dev.vars\n")
    git(root, "add", ".gitignore")
    git(root, "commit", "-qm", "base")
    return root


def manager(repo, *args, fails=False):
    result = subprocess.run(["bash", str(MANAGER), *args], cwd=repo, capture_output=True, text=True)
    assert (result.returncode != 0) == fails, (args, result.stdout, result.stderr)
    return result.stdout


def create(repo, branch, *args):
    output = manager(repo, "create", branch, *args)
    data = dict(line.split("=", 1) for line in output.splitlines() if line.startswith("WORKTREE_"))
    path = Path(data["WORKTREE_PATH"])
    assert git(path, "rev-parse", "HEAD") == data["WORKTREE_BASE"]
    assert git(path, "branch", "--show-current") == branch
    return path


def test_phase_and_story_lifecycle(repo):
    phase = create(repo, "feat/phase", "--from", "main", "--codex")
    assert phase.parent.parent == Path(os.environ["CODEX_HOME"]) / "worktrees"
    assert phase.name == repo.name
    assert create(repo, "feat/phase") == phase
    assert create(repo, "feat/phase", "--codex") == phase
    assert str(phase) in manager(repo, "list")
    assert str(phase) in manager(repo, "switch", "feat/phase")
    assert "DEPS_STATUS=nothing-to-install" in manager(repo, "install-deps", "feat/phase")
    (phase / "base").touch()
    git(phase, "add", "base")
    git(phase, "commit", "-qm", "phase base")
    story = create(phase, "feat/phase-US-001", "--codex")
    assert (story / "base").exists()
    manager(repo, "remove", "feat/phase", "--keep-branch", fails=True)
    (story / "change").touch()
    manager(phase, "remove", "feat/phase-US-001", fails=True)
    git(story, "add", "change")
    git(story, "commit", "-qm", "story")
    manager(phase, "remove", "feat/phase-US-001", fails=True)
    manager(phase, "merge-all", "feat/phase-US-001", "--into", "feat/phase")
    assert (phase / "change").exists()
    manager(repo, "remove", "feat/phase-US-001", fails=True)
    manager(phase, "remove", "feat/phase-US-001")
    assert not story.exists()
    manager(repo, "remove", "feat/phase", "--keep-branch")
    assert not phase.exists()
    assert git(repo, "branch", "--list", "feat/phase") == "feat/phase"


def test_borrowed_checkout_is_never_claimed(repo):
    external = Path(os.environ["CODEX_HOME"]) / "worktrees/from-app/frontend"
    git(repo, "worktree", "add", "-qb", "feat/borrowed", str(external))
    assert create(repo, "feat/borrowed", "--codex") == external
    assert "[external]" in manager(repo, "list")
    manager(repo, "remove", "feat/borrowed", "--keep-branch", fails=True)
    assert external.is_dir()
    assert not (repo / ".worktrees").exists()


@pytest.mark.parametrize("host", ["", "claudeCode", "opencode", "codex"])
def test_classic_layout_by_default(repo, monkeypatch, host):
    monkeypatch.setenv("AIMI_HOST", host)
    (repo / ".env").write_text("fixture")
    wt = create(repo, "feat/local")
    assert wt == repo / ".worktrees/feat/local"
    assert (wt / ".env").read_text() == "fixture"
    manager(repo, "remove", "feat/local")
    assert not wt.exists()
    if host != "codex":
        manager(repo, "create", "feat/new", "--codex", fails=True)


def test_custom_root_explicit_copy_no_overwrite(repo, tmp_path, monkeypatch):
    root = tmp_path / "custom managed"
    monkeypatch.setenv("AIMI_CODEX_WORKTREE_ROOT", str(root))
    (repo / ".env").write_text("fixture")
    (repo / ".dev.vars").symlink_to(repo / ".env")
    (repo / ".env.local").write_text("not ignored")
    git(repo, "branch", "prior")
    path = create(repo, "prior", "--codex")
    assert path.parent.parent == root
    assert not (path / ".env").exists()
    manager(repo, "copy-env", "prior")
    assert (path / ".env").read_text() == "fixture"
    assert not (path / ".dev.vars").exists()
    assert not (path / ".env.local").exists()
    (path / ".env").write_text("local override")
    manager(repo, "copy-env", "prior")
    assert (path / ".env").read_text() == "local override"
    manager(repo, "remove", "prior", fails=True)
    (path / ".env").write_text("fixture")
    manager(repo, "remove", "prior")
    assert git(repo, "branch", "--list", "prior") == "prior"


def test_same_names_in_different_repositories_do_not_collide(repo):
    other = repo.parent / "backend"
    git(repo, "clone", "-q", str(repo), str(other))
    left = create(repo, "feat/same", "--codex")
    right = create(other, "feat/same", "--codex")
    assert left.parent != right.parent
    assert str(left) not in manager(other, "list")
    manager(other, "remove", "feat/same")
    assert left.is_dir()


def test_bad_inputs_cannot_trigger_external_cleanup_or_copy(repo, tmp_path, monkeypatch):
    manager(repo, "copy-env", "../other", fails=True)
    manager(repo, "create", "feat/missing", "--from", "absent", "--codex", fails=True)
    assert not git(repo, "branch", "--list", "feat/missing")
    checkout = create(repo, "feat/keep", "--codex")
    monkeypatch.setenv("AIMI_CODEX_WORKTREE_ROOT", str(tmp_path / "unrelated"))
    manager(repo, "remove", "feat/keep", fails=True)
    assert checkout.exists()
