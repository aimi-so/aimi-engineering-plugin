"""Summarize an explicit Aimi plan without changing the active task pointer."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import subprocess

CLI = Path(__file__).resolve().with_name("aimi-cli.sh")


def query(verb, *args):
    result = subprocess.run(
        ["bash", str(CLI), verb, *args], check=True, stdout=subprocess.PIPE,
        text=True, env=dict(os.environ, AIMI_HOST="codex", AIMI_PLUGIN_DIR=str(CLI.parent.parent)),
    )
    return json.loads(result.stdout)


def usage_state(path):
    stored = query("usage-validation-get", "--tasks-file", path)
    scope = (["--feature", stored["feature"], "--phase", str(stored["phase"])]
             if stored["scope"] == "phase" else ["--tasks-file", path])
    record = stored["record"] or {}
    required = query("usage-validation-required", *scope)
    return {"scope": stored["scope"], **validation_summary(record, required["validators"])}


def validation_summary(record, validators):
    parts = record.get("validators", {"usage": record} if record else {})
    results = {}
    for name in sorted(set(validators) | set(parts)):
        rule = validators.get(name, {})
        result = parts.get(name, {})
        state = result.get("status")
        if state == "skipped" and result.get("kind") == "not-applicable" and not rule.get("required"):
            state = "not-applicable"
        elif state not in ("passed", "failing", "skipped"):
            if result:
                state = "unknown"
            elif rule.get("required"):
                state = "pending"
            else:
                state = {"not-applicable": "not-applicable",
                         "disabled-by-operator": "skipped"}.get(rule.get("skipKind"), "unknown")
        results[name] = {"status": state, "reason": (result or rule).get("reason"),
                         "kind": result.get("kind", rule.get("skipKind"))}
    states = {r["status"] for r in results.values()}
    if record.get("status") == "failing":
        states.add("failing")
    priority = ("failing", "unknown", "pending", "skipped", "passed", "not-applicable")
    return {"status": next((s for s in priority if s in states), "unknown"), "validators": results}


def plan_paths(anchor, group):
    paths = {anchor}
    if not group:
        for side, other in (("backend", "frontend"), ("frontend", "backend")):
            suffix = f"-{side}-tasks.json"
            if anchor.name.endswith(suffix):
                sibling = anchor.with_name(anchor.name[:-len(suffix)] + f"-{other}-tasks.json")
                if sibling.is_file() and not sibling.is_symlink():
                    paths.add(sibling)
        return paths
    for sibling in group["siblings"]:
        path = anchor.parent / Path(sibling).name
        if path.is_symlink() or not path.name.endswith("-tasks.json"):
            raise ValueError("Invalid split member")
        paths.add(path)
    if len(paths) != group["total"] or len(group["siblings"]) != len(paths) - 1:
        raise ValueError("Incomplete split group")
    return paths


def summarize(anchor):
    anchor = Path(anchor).resolve()
    group = query("metadata", "--tasks-file", anchor).get("splitGroup") or {}
    paths = plan_paths(anchor, group)
    projects = []
    checks = Counter()
    implementation = Counter()
    for path in sorted(paths):
        view = query("status", "--tasks-file", path)
        doc = json.loads(path.read_text(encoding="utf-8"))
        member = doc["metadata"].get("splitGroup") or {}
        if bool(group) != bool(member):
            raise ValueError("Mismatched split markers")
        if group:
            names = {Path(s).name for s in member["siblings"]}
            if names != {p.name for p in paths - {path}} or member["total"] != len(paths):
                raise ValueError("Inconsistent split group")
        stories = []
        for story in doc["userStories"]:
            status = story.get("status") or "unknown"
            implementation[status] += 1
            verification = story.get("verification") or {}
            verdict = verification.get("status") or "unknown"
            checks[verdict] += 1
            reason = verification.get("skipReason")
            if status == "skipped" and not reason:
                reason = story.get("notes")
            stories.append({"id": story["id"], "status": status, "verification": verdict,
                            "reason": reason})
        if not stories or len(stories) != view["total"]:
            raise ValueError("Empty or changing task list")
        usage = usage_state(path)
        projects.append({"file": str(path), "project": member.get("project", "."),
                         "stories": stories, "usage": usage})
    usage = {p["usage"]["status"] for p in projects}
    if implementation["failed"] or checks["failed"] or "failing" in usage:
        overall = "failed"
    elif set(implementation) - {"completed", "skipped"}:
        overall = "in-progress"
    elif set(checks) - {"passed", "skipped"} or usage & {"pending", "unknown"}:
        overall = "unconfirmed"
    elif implementation["skipped"] or checks["skipped"] or "skipped" in usage:
        overall = "with-skips"
    else:
        overall = "passed"
    return {"implementation": implementation, "verification": checks,
            "overall": overall, "projects": projects}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tasks_file", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(summarize(args.tasks_file)))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.CalledProcessError) as error:
        parser.error(f"Cannot confirm plan completion: {error}")
