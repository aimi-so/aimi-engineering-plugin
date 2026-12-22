#!/usr/bin/env python3
"""Adapt Codex tool events to the existing Aimi policy hooks."""

import json
from pathlib import Path
import subprocess
import sys


HOOKS = Path(__file__).resolve().parent
PATCH_HEADERS = {
    "*** Add File: ": "Write",
    "*** Update File: ": "Edit",
    "*** Delete File: ": "Edit",
    "*** Move to: ": "Write",
}


def check_hook(hook, payload, cwd):
    result = subprocess.run(
        [sys.executable, str(HOOKS / hook)],
        input=json.dumps(payload),
        capture_output=True,
        cwd=cwd,
        text=True,
        check=False,
    )
    if result.stdout.strip():
        output = json.loads(result.stdout)
        decision = output.get("hookSpecificOutput", {})
        if decision.get("permissionDecision") == "deny":
            return decision.get("userMessage") or output.get("systemMessage")
    if result.returncode == 2:
        return result.stderr.strip() or "Aimi blocked this operation."
    if result.returncode:
        raise ValueError(result.stderr.strip() or f"{hook}: exit {result.returncode}")
    return None


def evaluate(payload):
    tool = payload["tool_name"]
    inner = payload["tool_input"]
    cwd = inner.get("cwd") or inner.get("workdir") or payload.get("cwd")
    if tool == "Bash":
        return check_hook("pre-bash-dispatcher.py", payload, cwd)
    if tool == "apply_patch":
        for line in inner.get("command", "").splitlines():
            for prefix, action in PATCH_HEADERS.items():
                if line.startswith(prefix):
                    event = dict(payload, tool_name=action)
                    event["tool_input"] = {"file_path": line[len(prefix):]}
                    reason = check_hook("guard-runtime-state.py", event, cwd)
                    if reason:
                        return reason
    return None


def main():
    try:
        reason = evaluate(json.load(sys.stdin))
    except (OSError, KeyError, TypeError, ValueError) as error:
        print(f"Aimi hook could not evaluate the Codex event: {error}", file=sys.stderr)
        return 1
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
