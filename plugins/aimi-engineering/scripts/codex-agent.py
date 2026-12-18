#!/usr/bin/env python3
"""Prepare native Codex agent arguments or explicitly run a local CLI worker."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from models import CATEGORIES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("category", choices=CATEGORIES)
    parser.add_argument("workdir", type=Path)
    parser.add_argument("--agent", help="Aimi agent name, such as aimi-codebase-researcher")
    parser.add_argument("--workspace-write", action="store_true")
    parser.add_argument("--inherit", action="store_true",
                        help="Use the parent model and effort for a native dispatch plan")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dispatch-plan", action="store_true",
                      help="Print native spawn_agent settings without launching a worker")
    mode.add_argument("--exec", action="store_true",
                      help="Run a standalone codex exec worker with the task from stdin")
    args = parser.parse_args()
    workdir = args.workdir.resolve(strict=True)
    if not workdir.is_dir():
        parser.error("workdir must be a directory")

    if args.inherit:
        if not args.dispatch_plan:
            parser.error("--inherit requires --dispatch-plan")
        print(json.dumps(dict(category=args.category, model="inherit", effort="inherit",
                              route="native", workdir=str(workdir), spawn_args={"fork_turns": "none"})))
        return 0

    root = Path(__file__).resolve().parents[1]
    env = dict(
        os.environ, AIMI_HOST="codex", AIMI_PLUGIN_DIR=str(root), AIMI_AGENT_MODE="true",
    )
    cli = ["bash", str(root / "scripts" / "aimi-cli.sh")]

    def setting(verb):
        output = subprocess.check_output(cli + [verb], cwd=workdir, env=env, text=True)
        return json.loads(output)[args.category]

    try:
        saved = setting("get-current-models")
        model = setting("resolve-models")
        if saved not in (None, "", "inherit") and saved != model:
            parser.error(f"{args.category}: configured model {saved!r} resolved to {model!r}; "
                         "refusing implicit substitution")
        effort = setting("resolve-efforts")
        if not isinstance(model, str) or not model.strip():
            parser.error(f"{args.category}: invalid resolved model")
        plan = dict(category=args.category, model=model, effort=effort)
        if args.dispatch_plan:
            spawn_args = {"fork_turns": "none"}
            if model != "inherit":
                spawn_args["model"] = model
            if effort != "inherit":
                spawn_args["reasoning_effort"] = effort
            print(json.dumps(dict(plan, route="native", workdir=str(workdir),
                                  spawn_args=spawn_args)))
            return 0
        print("Aimi worker request " + json.dumps(dict(plan, route="codex-exec")), file=sys.stderr)
        sandbox = "workspace-write" if args.workspace_write else "read-only"
        command = ["codex", "exec", "--ephemeral", "--sandbox", sandbox]
        if model != "inherit":
            command.extend(["--model", model])
        if effort != "inherit":
            command.extend(["-c", "model_reasoning_effort=" + json.dumps(effort)])
        if args.agent:
            names = [
                path for path in (root / "agents").glob("*/*.md")
                if path.parent.name != "references" and path.stem == args.agent
            ]
            if len(names) != 1:
                parser.error("unknown or ambiguous agent: " + args.agent)
        task = sys.stdin.read()
        if not task.strip():
            parser.error("missing task prompt")
        directives = (root / "skills" / "aimi-workflow" / "SKILL.md").read_text(encoding="utf-8")
        prompt = (
            f"Use the Aimi plugin at {root}. You are the assigned {args.category} worker.\n"
            "Perform the assigned task directly. Dispatch only distinct child tasks "
            "required by its workflow. Never dispatch yourself.\n\n"
            f"Codex runtime instructions:\n{directives}\n\n"
        )
        if args.agent:
            specification = names[0].read_text(encoding="utf-8")
            prompt += f"Agent specification from {names[0]}:\n{specification}\n\n"
        return subprocess.run(
            command + ["-"], input=prompt + "Assigned task:\n" + task,
            text=True, cwd=workdir, env=env, check=False,
        ).returncode
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(f"Unable to start Codex agent: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
