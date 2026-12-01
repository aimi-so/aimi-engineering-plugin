"""Tests for `usage-agent-diff`, the read-only list of agent-facing files a diff touched.

Every case drives the verb through the tree's own aimi-cli.sh against a
throwaway git repository, so the flag handling, the confinement and the
crossing into usage_agent_diff.py are measured together.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
CLI = SCRIPTS / "aimi-cli.sh"
sys.path.insert(0, str(SCRIPTS))

import usage_agent_diff as U  # noqa: E402


def _env(home):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and not k.startswith("AIMI_")}
    env.update(
        HOME=str(home), XDG_CONFIG_HOME=str(home / "xdg"),
        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com",
    )
    return env


class Repo:
    def __init__(self, tmp_path):
        self.env = _env(tmp_path)
        self.root = tmp_path / "repo"
        self.root.mkdir()
        (self.root / ".aimi").mkdir()
        self.git("init", "-q", "-b", "main")
        self.write("README.md", "base")
        self.commit("base")
        self.git("tag", "base")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=str(self.root), env=self.env,
                              capture_output=True, text=True, check=True).stdout

    def write(self, rel, text="x"):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, message="c"):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def verb(self, *args, cwd=None):
        return subprocess.run(["bash", str(CLI), "usage-agent-diff", *args],
                              cwd=str(cwd or self.root), env=self.env,
                              capture_output=True, text=True, timeout=60)

    def answer(self, *args):
        proc = self.verb("--base", "base", *args)
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout)


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path)


def paths(answer):
    return [(f["path"], f["category"]) for f in answer["files"]]


def test_agent_diff_lists_each_category(repo):
    repo.write("src/mcp/server.py")
    repo.write(".mcp.json", "{}")
    repo.write("app/tools/search.ts")
    repo.commit("agent surface")
    out = repo.answer()
    assert sorted(out) == ["base", "count", "files", "mergeBase", "project"]
    assert out["base"] == "base"
    assert out["mergeBase"] == repo.git("rev-parse", "base").strip()
    assert out["count"] == 3
    assert paths(out) == [
        (".mcp.json", "mcp-config"),
        ("app/tools/search.ts", "tool-definition"),
        ("src/mcp/server.py", "tool-definition"),
    ]
    assert [f["path"] for f in out["files"]] == sorted(f["path"] for f in out["files"])


def test_agent_diff_ignores_unrelated_and_prompt_files(repo):
    repo.write("src/app.py")
    repo.commit("unrelated")
    assert repo.answer()["count"] == 0
    assert repo.answer()["files"] == []
    repo.write("prompts/system.md", "You are an agent")
    repo.commit("prompt")
    assert repo.answer() == {**repo.answer(), "count": 0, "files": []}


def test_agent_diff_skips_deleted_and_renamed_sources(repo):
    repo.write(".mcp.json", "{}")
    repo.write("lib/tools/old.py", "def tool():\n    return 1\n" * 5)
    repo.commit("add")
    repo.git("tag", "-f", "base")
    repo.git("rm", "-q", ".mcp.json")
    repo.git("mv", "lib/tools/old.py", "lib/tools/new.py")
    repo.commit("delete and rename")
    assert paths(repo.answer()) == [("lib/tools/new.py", "tool-definition")]


def test_agent_diff_lists_uncommitted_edit(repo):
    repo.write("app/tools/search.ts", "a")
    repo.commit("tool")
    repo.git("tag", "-f", "base")
    repo.write("app/tools/search.ts", "b")
    assert paths(repo.answer()) == [("app/tools/search.ts", "tool-definition")]


def test_agent_diff_ignores_test_and_vendor_paths(repo):
    for rel in ("tests/tools/search.py", "vendor/mcp/server.py", "web/tools/search.test.ts",
                "src/mcp/__tests__/server.py", "node_modules/x/tools/a.js", "tools/search.spec.ts",
                "tools/test_search.py", "tools/search_test.go", "fixtures/.mcp.json"):
        repo.write(rel)
    repo.write("tools/real.py")
    repo.commit("mixed")
    assert paths(repo.answer()) == [("tools/real.py", "tool-definition")]


def _refusal(proc, needle="usage-agent-diff"):
    assert proc.returncode == 1, (proc.returncode, proc.stderr)
    assert proc.stdout == ""
    assert needle in proc.stderr


def test_agent_diff_refusals(repo, tmp_path):
    _refusal(repo.verb())
    _refusal(repo.verb("--base", "-bad"))
    _refusal(repo.verb("--base", "a..b"))
    _refusal(repo.verb("--base", "no space"))
    _refusal(repo.verb("--base", "does-not-exist"))
    _refusal(repo.verb("--base", "base", "--bogus"))
    outside = tmp_path / "outside"
    outside.mkdir()
    _refusal(repo.verb("--base", "base", "--project", str(outside)))
    _refusal(repo.verb("--base", "base", "--project", str(repo.root / "missing")))

    # a project directory that is in no git repository
    plain = tmp_path / "plain"
    (plain / ".aimi").mkdir(parents=True)
    (plain / "sub").mkdir()
    proc = subprocess.run(["bash", str(CLI), "usage-agent-diff", "--base", "main", "--project", str(plain / "sub")],
                          cwd=str(plain), env=repo.env, capture_output=True, text=True, timeout=60)
    _refusal(proc)

    # no python3 on PATH
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for tool in ("bash", "git", "jq", "cat", "dirname", "basename", "realpath", "readlink", "pwd", "mkdir",
                 "sed", "awk", "grep", "tr", "head", "tail", "date", "uname", "cut", "printf", "env", "ls"):
        found = shutil.which(tool)
        if found:
            os.symlink(found, bindir / tool)
    proc = subprocess.run(["bash", str(CLI), "usage-agent-diff", "--base", "base"], cwd=str(repo.root),
                          env=dict(repo.env, PATH=str(bindir)), capture_output=True, text=True, timeout=60)
    _refusal(proc)
    assert "python3" in proc.stderr


def test_agent_diff_patterns_have_two_categories():
    assert sorted(U.AGENT_FILE_PATTERNS) == ["mcp-config", "tool-definition"]
    for category, patterns in U.AGENT_FILE_PATTERNS.items():
        assert patterns, category
