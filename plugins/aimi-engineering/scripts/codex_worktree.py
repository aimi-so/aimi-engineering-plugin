"""Manage linked Codex checkouts through the owning repository's Git registry."""

import filecmp
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def _git(repo, *args):
    env = {k: v for k, v in os.environ.items() if k not in {
        "GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
    }}
    return subprocess.check_output(
        ["git", "-C", str(repo), *args], env=env, stdin=subprocess.DEVNULL,
    )


def _text(repo, *args):
    return os.fsdecode(_git(repo, *args)).rstrip("\n")


def _base():
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    root = Path(os.environ.get("AIMI_CODEX_WORKTREE_ROOT") or home / "worktrees")
    if not root.is_absolute() or root.resolve() == Path(root.anchor):
        raise ValueError("expected an absolute Codex worktree root")
    return root.resolve()


def _main(repo):
    common = (repo / _text(repo, "rev-parse", "--git-common-dir")).resolve(strict=True)
    if common.name != ".git" or not common.is_dir():
        raise ValueError("cannot identify the main checkout")
    return common.parent


def _entries(repo):
    base = _base()
    if not base.is_dir():
        return
    main = _main(repo)
    records = _text(main, "-c", "core.quotePath=false", "worktree", "list", "--porcelain")
    for record in records.split("\n\n"):
        fields = {}
        for line in record.splitlines():
            key, _, value = line.partition(" ")
            fields[key] = value
        ref = fields.get("branch", "")
        if not ref.startswith("refs/heads/") or "prunable" in fields:
            continue
        path = Path(fields["worktree"])
        if path.parent.parent != base or path.name != main.name or path == main:
            continue
        pointer = path / ".git"
        if not pointer.is_file() or pointer.is_symlink() or path.resolve() != path:
            continue
        raw = pointer.read_text().rstrip("\n")
        if not raw.startswith("gitdir: "):
            continue
        gitdir = (path / raw[8:]).resolve()
        if gitdir.parent != main / ".git/worktrees" or not gitdir.is_dir():
            continue
        if (gitdir / "gitdir").read_text().rstrip("\n") != str(pointer):
            continue
        if (gitdir / "HEAD").read_text().rstrip("\n") == "ref: " + ref:
            yield ref[len("refs/heads/"):], path, gitdir


def registered(repo, branch=None, directory=None):
    if os.environ.get("AIMI_HOST") != "codex" or not (branch or directory):
        return None
    try:
        for name, path, _ in _entries(Path(repo).resolve(strict=True)):
            if (not branch or name == branch) and (not directory or path == Path(directory)):
                return str(path)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        return None
    return None


def verify_directory(root, directory):
    root = Path(root).resolve()
    for repo in (root, root / Path(directory).name):
        if (repo / ".git").is_dir() and repo.resolve().is_relative_to(root) and registered(repo, directory=directory):
            return True
    return False


def _owner(path, branch, gitdir):
    marker = gitdir / "aimi-worktree.json"
    if not marker.is_file() or marker.is_symlink():
        return None
    data = json.loads(marker.read_text())
    if (isinstance(data, dict) and data.get("path") == str(path)
            and data.get("branch") == branch and isinstance(data.get("created_branch"), bool)
            and isinstance(data.get("parent"), str)):
        return data
    return None


def _create(repo, branch, start):
    main = _main(repo)
    base = _base()
    if base.is_relative_to(main):
        raise ValueError("use normal Aimi creation inside the repository")
    _git(repo, "check-ref-format", "--branch", branch)
    _git(repo, "rev-parse", "--verify", "--end-of-options", start + "^{commit}")
    existing = bool(_text(repo, "branch", "--list", branch, "--format=%(refname)"))
    args = [] if existing else ["--no-track", "-b", branch]
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    parent = Path(tempfile.mkdtemp(prefix="aimi-", dir=base))
    path = parent / main.name
    try:
        _git(repo, "worktree", "add", *args, str(path), branch if existing else start)
    except subprocess.CalledProcessError:
        if not any(parent.iterdir()):
            parent.rmdir()
        raise
    gitdir = Path(_text(path, "rev-parse", "--absolute-git-dir"))
    with (gitdir / "aimi-worktree.json").open("x") as marker:
        json.dump(dict(path=str(path), branch=branch, created_branch=not existing,
                       parent=str(repo)), marker)
    return path


def _remove(repo, branch, path, gitdir, keep):
    owner = _owner(path, branch, gitdir)
    if not owner or owner["parent"] != str(repo) or Path.cwd().resolve().is_relative_to(path):
        raise ValueError("refusing to remove an active or unowned worktree")
    for child_name, child, child_gitdir in _entries(repo):
        child_owner = _owner(child, child_name, child_gitdir)
        if child_owner and child_owner.get("parent") == str(path):
            raise ValueError("preserving parent of " + child_name)
    for local in path.iterdir():
        if local.name.startswith((".env", ".dev.vars")) and _ignored(path, local.name):
            source = _main(repo) / local.name
            if (local.is_symlink() or source.is_symlink() or not local.is_file()
                    or not source.is_file() or not filecmp.cmp(local, source, shallow=False)):
                raise ValueError("preserving modified local configuration " + local.name)
    if _git(path, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("preserving worktree with local changes")
    delete = owner["created_branch"] and not keep
    if delete:
        try:
            _git(repo, "merge-base", "--is-ancestor", "refs/heads/" + branch, "HEAD")
        except subprocess.CalledProcessError as error:
            raise ValueError("branch is not merged into the creating checkout") from error
    _git(repo, "worktree", "remove", str(path))
    if path.parent.is_dir() and not any(path.parent.iterdir()):
        path.parent.rmdir()
    if delete:
        _git(repo, "branch", "-d", "--", branch)


def _ignored(repo, name):
    try:
        _git(repo, "check-ignore", "-q", "--", name)
    except subprocess.CalledProcessError as error:
        if error.returncode != 1:
            raise
        return False
    return True


def _copy_env(repo, path):
    for source in _main(repo).iterdir():
        if not re.fullmatch(r"\.(env|dev\.vars)(\.[\w.-]+)?", source.name):
            continue
        if source.name.endswith((".example", ".backup")) or source.is_symlink() or not source.is_file():
            continue
        dest = path / source.name
        if dest.exists() or dest.is_symlink():
            continue
        if not _ignored(path, source.name) or not _ignored(source.parent, source.name):
            continue
        with source.open("rb") as src, open(dest, "xb", opener=lambda p, f: os.open(p, f, 0o600)) as dst:
            shutil.copyfileobj(src, dst)


def run(mode, root, value="", arg=""):
    if os.environ.get("AIMI_HOST") != "codex":
        raise ValueError("Codex worktrees require AIMI_HOST=codex")
    if mode == "verify":
        return 0 if verify_directory(root, value) else 1
    repo = Path(root).resolve(strict=True)
    entries = list(_entries(repo))
    if mode == "list":
        for name, path, gitdir in entries:
            owner = "Aimi" if _owner(path, name, gitdir) else "external"
            print(f"  {name} [{owner}] {path}")
        return 0
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9/_-]*", value):
        raise ValueError("invalid branch name")
    for name, path, gitdir in entries:
        if name != value:
            continue
        if mode in ("branch", "create"):
            print(path)
        elif mode == "remove":
            _remove(repo, name, path, gitdir, arg == "true")
        elif mode == "copy-env":
            _copy_env(repo, path)
        else:
            raise ValueError("unknown action")
        return 0
    if mode == "create":
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9/_-]*", arg):
            raise ValueError("invalid base")
        print(_create(repo, value, arg))
        return 0
    return 1


if __name__ == "__main__":
    try:
        sys.exit(run(*sys.argv[1:]))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"Codex worktree: {error}")
