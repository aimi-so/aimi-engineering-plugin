#!/usr/bin/env python3
"""Check a native story worker's result before the coordinator changes story state."""

import argparse
import json
from pathlib import Path
import subprocess
import sys


MAX_RESUMES = 2


def assess(result, resumes, committed, blocker):
    if not isinstance(result, dict):
        return "inspect"
    if result.get("status") == "skipped":
        return "gate"
    if committed or result.get("commit"):
        return "verify-commit"
    verify = result.get("verify")
    if blocker or (isinstance(verify, dict) and verify.get("exit") not in (None, 0)):
        return "blocked"
    if result.get("status") not in ("failed", "ok"):
        return "inspect"
    if resumes >= MAX_RESUMES:
        return "escalate"
    return "followup_task"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workdir", type=Path)
    parser.add_argument("--initial-head", required=True)
    parser.add_argument("--resumes", type=int, choices=range(MAX_RESUMES + 1), required=True)
    parser.add_argument("--blocker", help="Confirmed technical blocker or user stop, without secrets")
    args = parser.parse_args()

    def git(*flags):
        return subprocess.check_output(["git", "-C", str(args.workdir), *flags], text=True).strip()

    try:
        result = json.load(sys.stdin)
        if not args.workdir.is_absolute() or Path(git("rev-parse", "--show-toplevel")).resolve() != args.workdir.resolve():
            parser.error("use the absolute root of the assigned story worktree")
        initial = git("rev-parse", "--verify", "--end-of-options", args.initial_head + "^{commit}")
        if initial != args.initial_head:
            parser.error("initial HEAD must be the full commit ID recorded before dispatch")
        head = git("rev-parse", "HEAD")
        dirty = bool(git("status", "--porcelain"))
        action = assess(result, args.resumes, head != initial, args.blocker)
        print(json.dumps({"action": action, "dirty": dirty, "head": head, "resumes": args.resumes}))
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
