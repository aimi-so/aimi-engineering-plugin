"""The agent-facing files a run's diff touched.

The module behind `usage-agent-diff`. It answers one question from git alone,
read-only: which tool-definition and MCP-configuration files did the diff since
the merge-base of a ref and HEAD add or modify. A caller whose plan declared no
mcp, agent-cli or api surface uses the answer to notice an agent surface that
went undeclared, instead of silently skipping the agent-consumer validator.

  main --project <dir> --base <ref>

prints one JSON object:

  project, base, mergeBase, count, files

`files` is a path-sorted array of `{path, category}`, paths relative to
`project`, and `category` is a key of AGENT_FILE_PATTERNS.

WHAT IS READ. Tracked files changed between the merge-base and the working
tree, committed or not (`git diff --name-status --no-renames`). Renames are
disabled so a moved file is its old path deleted and its new path added, and
only the new one can be listed. A deleted file is never listed. Untracked files
are invisible to the diff and so are not listed until they are staged.

WHAT IS IGNORED. A path with a segment in IGNORED_SEGMENTS, or a file name that
matches IGNORED_FILE_PATTERNS, is dropped even when it matches a category
pattern: a fixture or a test double of a tool is not the product's tool.

WHAT IS NOT A CATEGORY. Prompt files. The agent-consumer validator calls tools;
it cannot exercise a system prompt, so flagging one would ask about a surface
no charter can cover. The module also decides nothing about the plan: whether
an agent surface was declared is the caller's question.

THE PATTERNS live in AGENT_FILE_PATTERNS and nowhere else. A pattern is a regex
searched against the whole posix path relative to `project`, case-insensitive.
"""

import fnmatch
import json
import os
import re
import subprocess
import sys

VERB = "usage-agent-diff"

CATEGORY_MCP_CONFIG = "mcp-config"
CATEGORY_TOOL_DEFINITION = "tool-definition"

# Source and data extensions a tool definition is written in. Markdown and other
# prose are left out on purpose: they describe a tool, they do not define one.
_CODE = r"(?:py|ts|tsx|js|jsx|mjs|cjs|go|rs|java|kt|rb|json|ya?ml)"

# Order matters only for a path that matches both: the first category wins, so
# an MCP configuration file is never reported as a tool definition.
AGENT_FILE_PATTERNS = {
    CATEGORY_MCP_CONFIG: [
        # .mcp.json, mcp.json, .mcp.yaml, mcp.config.json, mcp-config.json,
        # mcp_servers.json, claude_desktop_config.json, at any depth.
        r"(?:^|/)\.?mcp(?:[._-]?(?:config|servers?))?\.(?:json|ya?ml|toml)$",
        r"(?:^|/)claude_desktop_config\.json$",
    ],
    CATEGORY_TOOL_DEFINITION: [
        # A server's source: anything under an mcp or mcp-server directory.
        r"(?:^|/)mcp(?:[_-]?servers?)?/.+\." + _CODE + r"$",
        # A tools directory of code or schemas: app/tools/search.ts.
        r"(?:^|/)tools/.+\." + _CODE + r"$",
        # A tool module by name: search_tool.py, search.tool.ts, tools.py,
        # tool_definitions.json, tools.json.
        r"(?:^|/)[^/]+[._-]tool\." + _CODE + r"$",
        r"(?:^|/)tool[s]?(?:[._-]definitions?)?\." + _CODE + r"$",
        r"(?:^|/)tool[._-]definitions?\." + _CODE + r"$",
    ],
}

IGNORED_SEGMENTS = frozenset(
    {"test", "tests", "__tests__", "spec", "fixtures", "vendor", "node_modules", "third_party"}
)
IGNORED_FILE_PATTERNS = ("test_*", "*_test.*", "*.test.*", "*.spec.*")

_COMPILED = {
    category: [re.compile(p, re.IGNORECASE) for p in patterns]
    for category, patterns in AGENT_FILE_PATTERNS.items()
}


def _die(message):
    sys.stderr.write("Error: " + VERB + ": " + message + "\n")
    sys.exit(1)


def is_ignored(path):
    """True for a test, fixture or vendored path, however well it matches."""
    parts = path.split("/")
    if any(part in IGNORED_SEGMENTS for part in parts):
        return True
    name = parts[-1]
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in IGNORED_FILE_PATTERNS)


def classify(path):
    """The category of an agent-facing path, or None."""
    if is_ignored(path):
        return None
    for category, patterns in _COMPILED.items():
        if any(p.search(path) for p in patterns):
            return category
    return None


def _git(project, *args):
    return subprocess.run(
        ["git", "-C", project, *args], capture_output=True, text=True, timeout=60
    )


def agent_diff(project, base):
    """The result object for `project` against `base`; exits 1 on bad input."""
    if not os.path.isdir(project):
        _die("project directory does not exist: " + project)
    if _git(project, "rev-parse", "--git-dir").returncode != 0:
        _die("not a git repository: " + project)
    resolved = _git(project, "rev-parse", "--verify", "--quiet", base + "^{commit}")
    if resolved.returncode != 0 or not resolved.stdout.strip():
        _die("base does not resolve to a commit: " + base)
    merge_base = _git(project, "merge-base", base, "HEAD")
    sha = merge_base.stdout.strip()
    if merge_base.returncode != 0 or not sha:
        _die("no merge-base between " + base + " and HEAD")
    diff = _git(project, "diff", "--name-status", "--no-renames", "--relative", "-z", sha, "--")
    if diff.returncode != 0:
        _die("git diff failed: " + diff.stderr.strip())
    # -z with --name-status: STATUS NUL PATH NUL, repeated (no renames, so one path each).
    fields = diff.stdout.split("\0")
    files = []
    for i in range(0, len(fields) - 1, 2):
        status, path = fields[i], fields[i + 1]
        if not status or not path or status.startswith("D"):
            continue
        category = classify(path)
        if category:
            files.append({"path": path, "category": category})
    files.sort(key=lambda f: f["path"])
    return {
        "project": os.path.realpath(project),
        "base": base,
        "mergeBase": sha,
        "count": len(files),
        "files": files,
    }


def main(argv):
    project, base = None, None
    args = argv[1:]
    while args:
        flag = args.pop(0)
        if flag in ("--project", "--base") and args:
            value = args.pop(0)
            if flag == "--project":
                project = value
            else:
                base = value
        else:
            _die("unknown or incomplete flag: " + flag)
    if not base:
        _die("--base is required")
    if not re.match(r"^[a-zA-Z0-9][a-zA-Z0-9/_.-]*$", base) or ".." in base:
        _die("invalid base ref name: " + base)
    sys.stdout.write(json.dumps(agent_diff(project or os.getcwd(), base)) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
