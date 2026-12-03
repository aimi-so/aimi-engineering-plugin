#!/usr/bin/env python3
"""research_oq.py -- the read-only doubt check behind `research-oq-check`.

A research file leaves its unsettled doubts in a `## Open Questions` section
whose format is fixed by commands/references/research-open-questions.md. This
module reads that section and, for each doubt that names an identifier and a
cited file, checks the identifier against the cited file and then against the
project, and answers with evidence or with what it tried. Nothing is written,
nothing is executed and no subprocess is started, so a name taken from a
document never reaches a shell.

What it will settle is deliberately narrow. A doubt is `settled` only when the
cited file holds the name as a fixed string. A search that finds nothing
(`not-found`) proves nothing, because a name search cannot show that something
is absent. Which topics a caller must never settle at all is the caller's
judgment, not this module's.

Path rules. The research file ARGUMENT is confined by aimi-cli.sh before this
module starts. The cited paths come out of the document, so they are confined
here with tasks.confined_spec_path, the one place that rule is decided, and
then refused when they fall under `.aimi/` outside `.aimi/solutions/`, or name
a secrets file.
"""

import argparse
import json
import os
import re
import sys

from sanitize import rm_sanitize
from tasks import confined_spec_path

HEADING = "## Open Questions"
LABEL_CITED = " | cited: "
LABEL_TRIED = " | tried: "
LABEL_NAME = " | name: "
ENTRY_RE = re.compile(r"^[-*] ")

# The Phase 2.4 symbol rule (commands/references/plan/phase-2-4-codebase-cross-check.md).
SYMBOL_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:-]{5,99}$")
STOPLIST = frozenset(
    {"id", "get", "set", "User", "Service", "data", "result", "error", "value", "name"}
)

# The Phase 2.4 exclude-dir set.
EXCLUDE_DIRS = frozenset(
    {".git", ".worktrees", "node_modules", ".aimi", "vendor", "dist", "build",
     ".next", "coverage", ".cache"}
)

EVIDENCE_TEXT_MAX = 120
MAX_FILE_BYTES = 1024 * 1024
MAX_FILES_SCANNED = 50000

# A trailing suffix a gate writes onto an entry once it is decided. The anchor
# counts such entries, so they are checked like any other; the suffix is not
# part of the name or the path.
_SUFFIX_RE = re.compile(r"\s*\[(?:resolved|deferred):[^\]]*\]\s*$")
_CITED_LINE_RE = re.compile(r"^(.*?):(\d+)(?:-\d+)?$")

_SECRET_PREFIXES = (".env", "id_rsa", "id_ed25519", "id_ecdsa")
_SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx")
_SECRET_WORDS = ("credential", "secret")


def parse_open_questions(text):
    """Return the entries of the `## Open Questions` section of `text`.

    Each entry is a dict with `n` (1-based position among all top-level
    entries), `doubt`, `cited`, `tried` and `name` (None when absent). Fields
    are found by their label tokens, never by splitting on every `|`, so a
    `tried:` value may hold a pipe. The same rule as the reference, in the same
    shape as the test-local reader of test_research_open_questions.py.
    """
    lines = text.split("\n")
    start = next((i for i, ln in enumerate(lines) if ln.startswith(HEADING)), None)
    if start is None:
        return []
    body = []
    for ln in lines[start + 1:]:
        if ln.startswith("## "):
            break
        body.append(ln)
    if [ln.strip() for ln in body if ln.strip()] == ["None"]:
        return []
    entries = []
    for ln in body:
        if not ENTRY_RE.match(ln):
            continue
        item = ln[2:]
        doubt, sep, rest = item.partition(LABEL_CITED)
        cited = tried = name = None
        if sep:
            cited_and_more, sep2, after = rest.partition(LABEL_TRIED)
            cited = cited_and_more
            if sep2:
                tried, sep3, name_value = after.partition(LABEL_NAME)
                name = name_value if sep3 else None
        entries.append(
            {
                "n": len(entries) + 1,
                "doubt": doubt,
                "cited": cited,
                "tried": tried,
                "name": name,
            }
        )
    return entries


def is_secrets_file(path):
    """True when the basename of `path` names a file this check must never open."""
    base = os.path.basename(path.rstrip("/")).lower()
    if not base:
        return False
    if base.startswith(_SECRET_PREFIXES) or base.endswith(_SECRET_SUFFIXES):
        return True
    return any(word in base for word in _SECRET_WORDS)


def valid_symbol(name):
    return bool(name) and SYMBOL_RE.match(name) is not None and name not in STOPLIST


def _clean_value(value):
    if value is None:
        return None
    value = _SUFFIX_RE.sub("", value).strip()
    if len(value) >= 2 and value[0] == "`" and value[-1] == "`":
        value = value[1:-1].strip()
    return value or None


def _parse_cited(cited):
    """Split `<path>[:<line>]` into (path, line-or-None); None for no citation."""
    value = _clean_value(cited)
    if value is None or value.lower() == "none":
        return None, None
    match = _CITED_LINE_RE.match(value)
    if match:
        return match.group(1).strip(), int(match.group(2))
    return value, None


def _evidence(rel, lineno, line):
    """`<path>:<line>: <text>`, the text sanitized and cut to 120 characters."""
    text = rm_sanitize(" ".join(line.split()), EVIDENCE_TEXT_MAX)
    return "%s:%d: %s" % (rel, lineno, text)


def _decode(data):
    if b"\0" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _relative_cited(project_root, path):
    """The cited path as a path relative to the project root, or None when an
    absolute path lies elsewhere."""
    if not os.path.isabs(path):
        return path
    for root in {project_root, os.path.realpath(project_root)}:
        prefix = root.rstrip("/") + "/"
        if path.startswith(prefix):
            return path[len(prefix):]
    return None


def _refusal(project_root, path):
    """Return (reason, rel): reason is None when `path` may be read, otherwise
    the plain-words cause it may not; rel is the normalized project-relative
    path, which is the one confined and the one read."""
    rel = _relative_cited(project_root, path)
    if rel is None:
        return "the cited path lies outside the project root", None
    rel = os.path.normpath(rel)
    if rel == ".." or rel.startswith("../"):
        return "the cited path resolves outside the project root", None
    if is_secrets_file(rel):
        return "the cited path names a secrets file", None
    parts = rel.split("/")
    if ".aimi" in parts:
        if parts[:2] != [".aimi", "solutions"] or ".aimi" in parts[1:]:
            return "the cited path is under .aimi/ outside .aimi/solutions/", None
        if not confined_spec_path(project_root, rel, subtree=".aimi/solutions")[1]:
            return "the cited path resolves outside .aimi/solutions/", None
    if not confined_spec_path(project_root, rel)[1]:
        return "the cited path resolves outside the project root", None
    full = os.path.join(project_root, rel)
    if os.path.exists(full):
        real = os.path.realpath(full)
        if is_secrets_file(real):
            return "the cited path leads to a secrets file", None
        aimi = os.path.realpath(os.path.join(project_root, ".aimi"))
        solutions = os.path.join(aimi, "solutions")
        if (real == aimi or real.startswith(aimi + os.sep)) and not (
            real == solutions or real.startswith(solutions + os.sep)
        ):
            return "the cited path leads under .aimi/ outside .aimi/solutions/", None
    return None, rel


def _find_in_text(text, name, preferred_line):
    """The (lineno, line) holding `name` as a fixed string: the preferred line
    when it holds it, otherwise the first line that does."""
    lines = text.split("\n")
    if preferred_line and 1 <= preferred_line <= len(lines) and name in lines[preferred_line - 1]:
        return preferred_line, lines[preferred_line - 1]
    for idx, line in enumerate(lines, 1):
        if name in line:
            return idx, line
    return None


def search_project(project_root, name):
    """Fixed-string search of the project for `name`.

    In-process (os.walk): the name never reaches a shell. Skips the Phase 2.4
    exclude-dir set, symlinks, secrets files, files that are large or do not
    decode, and walks in sorted path order so the first hit is deterministic.
    Returns (hit, stats): hit is (relpath, lineno, line) or None; stats carries
    `files` (read) and `stopped` (True when the file cap ended the walk).
    """
    stats = {"files": 0, "stopped": False}
    for dirpath, dirnames, filenames in os.walk(project_root, followlinks=False):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in EXCLUDE_DIRS and not os.path.islink(os.path.join(dirpath, d))
        )
        for fname in sorted(filenames):
            full = os.path.join(dirpath, fname)
            if os.path.islink(full) or is_secrets_file(fname):
                continue
            try:
                if os.path.getsize(full) > MAX_FILE_BYTES:
                    continue
                with open(full, "rb") as fh:
                    data = fh.read()
            except OSError:
                continue
            if stats["files"] >= MAX_FILES_SCANNED:
                stats["stopped"] = True
                return None, stats
            stats["files"] += 1
            text = _decode(data)
            if text is None:
                continue
            found = _find_in_text(text, name, None)
            if found:
                rel = os.path.relpath(full, project_root).replace(os.sep, "/")
                return (rel, found[0], found[1]), stats
    return None, stats


def _result(entry, status, name, cited, evidence, tried):
    return {
        "anchor": entry["anchor"],
        "status": status,
        "name": name,
        "cited": cited,
        "evidence": evidence,
        "tried": tried,
    }


def check_entry(entry, project_root):
    """Check one parsed entry (with its `anchor`) against its cited file and the project."""
    name = _clean_value(entry.get("name"))
    cited_raw = _clean_value(entry.get("cited"))
    path, line = _parse_cited(entry.get("cited"))
    cited_out = None if cited_raw is None or cited_raw.lower() == "none" else cited_raw

    if name is None:
        return _result(entry, "not-checkable", None, cited_out, None,
                       "Nothing was read or searched: the doubt carries no name to look for.")
    if not valid_symbol(name):
        return _result(
            entry, "not-checkable", rm_sanitize(name, 100), cited_out, None,
            "Nothing was read or searched: the name is too short, too generic or not a "
            "plain identifier, so a search for it would prove nothing.",
        )
    if path is None:
        return _result(entry, "not-checkable", name, None, None,
                       "Nothing was read or searched: the doubt cites no file to check the name against.")

    reason, rel = _refusal(project_root, path)
    if reason:
        return _result(entry, "refused", name, cited_out, None,
                       "Nothing was read or searched: " + reason + ".")

    full = os.path.join(project_root, rel)
    cited_state = "the cited file does not exist"
    if os.path.isfile(full):
        try:
            with open(full, "rb") as fh:
                data = fh.read(MAX_FILE_BYTES + 1)
        except OSError:
            data = None
        text = None if data is None or len(data) > MAX_FILE_BYTES else _decode(data)
        if text is None:
            cited_state = "the cited file could not be read as text"
        else:
            found = _find_in_text(text, name, line)
            if found:
                return _result(
                    entry, "settled", name, cited_out, _evidence(rel, found[0], found[1]),
                    "Read the cited file and found the name in it.",
                )
            cited_state = "the cited file does not hold the name"
    elif os.path.exists(full):
        cited_state = "the cited path is not a file"

    hit, stats = search_project(project_root, name)
    if hit:
        return _result(
            entry, "contradicted", name, cited_out, _evidence(*hit),
            "%s, so the project was searched for the name and it was found elsewhere." % cited_state.capitalize(),
        )
    tried = "%s, so the project was searched for the name (%d files read, .aimi/, vendored and build folders skipped) and nothing was found." % (
        cited_state.capitalize(), stats["files"])
    if stats["stopped"]:
        tried = "%s, so the project was searched for the name but the search stopped after %d files and found nothing in them." % (
            cited_state.capitalize(), stats["files"])
    tried += " A search that finds nothing settles nothing."
    return _result(entry, "not-found", name, cited_out, None, tried)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="research_oq.py")
    parser.add_argument("--file", required=True)
    parser.add_argument("--project-root", required=True)
    args = parser.parse_args(argv)
    try:
        with open(args.file, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError as exc:
        print("Error: research-oq-check: cannot read %s: %s" % (args.file, exc.strerror or exc), file=sys.stderr)
        return 1
    base = os.path.basename(args.file)
    entries = []
    for entry in parse_open_questions(text):
        entry["anchor"] = "%s:OQ%d" % (base, entry["n"])
        entries.append(check_entry(entry, args.project_root))
    print(json.dumps({"file": args.file, "checked": True, "entries": entries}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
