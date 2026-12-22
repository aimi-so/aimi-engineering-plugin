#!/usr/bin/env python3
"""The rule behind `verification.prototypeView`, the one prototype screen a
visual story names as `{"path": <prototype>, "anchor": <kind>:<name>}`.

Behind validate-tasks R31 (tasks.py), which imports this module only when a
story carries the key. Pure but for reading the one prototype file:

    prototype_view_findings(story, prototype_paths, project_root, derived_paths=None) -> [str]

An absent key draws nothing. A present key, an explicit null included, must be
an object with exactly `path` and `anchor`; `path` must be an entry of
`metadata.prototypePaths` that stays inside the project and exists; `anchor`
must be a line `index-prototype-anchors` could print for that file and must
select a slice of it. When `derived_paths` (`metadata.prototypeDerived`) lists
that path, the screen is refused: a derived prototype is only the visual
reference, and the structure reference is the original it derives from.

THE ANCHOR RESOLVES IF AND ONLY IF `extract-prototype-sections --anchors` PRINTS
A SLICE FOR THAT LINE, which is why this file owns no matching rule of its own:

    id:, tab:, heading:  prototype_anchors.scan + prototype_anchors.anchors,
                         the exact-then-case-folded match `extract` applies.
    view:                the awk scan aimi-cli.sh runs for a data-view anchor. It
                         is not the parser's: it reads one line at a time, wants
                         `<section` and the attribute on the same line, compares
                         the raw value lowercased (ASCII, as awk's tolower in a
                         C locale does) and does not collapse whitespace. A view
                         the parser lists and awk cannot cut is refused here.

The name is trimmed the way the CLI trims it before matching. A name that is
empty once trimmed, holds a newline (the CLI splits anchors on it) or holds a
character of `prototype_anchors.UNSAFE` (the CLI rejects it, and
index-prototype-anchors never prints one) is malformed.
"""

import os
import re

import prototype_anchors

FIELD = "verification.prototypeView"
KINDS = ("view", "id", "tab", "heading")
KEYS = ("path", "anchor")

_AWK_SPACE = " \t\n\r\f\v"
_AWK_VIEW = re.compile(rb'[<\s]data-view\s*=\s*"([^"]*)"')
_SHAPE_REMEDY = (
    'expected {"path": "<entry of metadata.prototypePaths>", '
    '"anchor": "<view|id|tab|heading>:<name>"}'
)
_ANCHOR_REMEDY = (
    "use a line index-prototype-anchors prints for that file: "
    "view:<name>, id:<id>, tab:<text> or heading:<text>"
)


def split_anchor(anchor):
    """`(kind, name)` of an anchor line, or None when it is not `<kind>:<name>`.

    The name is returned untrimmed and unchecked: whether it is usable is
    `_name_problem`'s question, so one anchor draws one sentence about itself.
    """
    if not isinstance(anchor, str):
        return None
    for kind in KINDS:
        if anchor.startswith(kind + ":"):
            return kind, anchor[len(kind) + 1 :]
    return None


def _name_problem(name):
    """Why a name cannot be an anchor of extract-prototype-sections, or None."""
    if not name.strip(_AWK_SPACE):
        return "has an empty name"
    if "\n" in name or "\r" in name:
        return "has a newline in its name"
    for char in prototype_anchors.UNSAFE:
        if char in name:
            return "has a name with the character " + char + ", which the CLI rejects"
    return None


def _view_resolves(path, name):
    """The data-view match of aimi-cli.sh's awk scan, line by line."""
    target = name.encode("utf-8", errors="surrogateescape").lower()
    with open(path, "rb") as handle:
        data = handle.read()
    for line in data.split(b"\n"):
        low = line.lower()
        if b"<section" not in low:
            continue
        found = _AWK_VIEW.search(low)
        if found is not None and found.group(1) == target:
            return True
    return False


def _parsed_resolves(path, kind, name):
    """prototype_anchors.extract's own choice: exact first, then case-folded."""
    _raw, elements = prototype_anchors.scan(path)
    candidates = [
        label for found, label, _el in prototype_anchors.anchors(elements) if found == kind
    ]
    if name in candidates:
        return True
    folded = name.casefold()
    return any(label.casefold() == folded for label in candidates)


def anchor_resolves(path, kind, name):
    """True when `extract-prototype-sections <path> --anchors "<kind>:<name>"`
    would print a slice. False for an unreadable file or an unusable name."""
    name = name.strip(_AWK_SPACE)
    if kind not in KINDS or _name_problem(name) is not None:
        return False
    try:
        if kind == "view":
            return _view_resolves(path, name)
        return _parsed_resolves(path, kind, name)
    except OSError:
        return False


def _shape_findings(value, echo):
    """The findings about the object itself, and `(path, anchor)` when each of
    the two is a usable string (else None for that one)."""
    findings = []
    if not isinstance(value, dict):
        findings.append(
            FIELD + " is not an object (value: " + echo(value) + "); " + _SHAPE_REMEDY + "."
        )
        return findings, None, None
    for key in value:
        if key not in KEYS:
            findings.append(
                FIELD + " has the unexpected key " + echo(key)
                + "; the only keys are path and anchor."
            )
    path = value.get("path")
    if not isinstance(path, str) or not path:
        findings.append(
            FIELD + ".path is not a non-empty string (value: " + echo(path) + "); "
            + _SHAPE_REMEDY + "."
        )
        path = None
    anchor = value.get("anchor")
    parts = split_anchor(anchor)
    if not isinstance(anchor, str) or not anchor:
        findings.append(
            FIELD + ".anchor is not a non-empty string (value: " + echo(anchor) + "); "
            + _ANCHOR_REMEDY + "."
        )
        anchor = None
    elif parts is None:
        findings.append(
            FIELD + ".anchor " + echo(anchor) + " is not <kind>:<name> for a kind of "
            + ", ".join(KINDS) + "; " + _ANCHOR_REMEDY + "."
        )
        anchor = None
    else:
        problem = _name_problem(parts[1])
        if problem is not None:
            findings.append(
                FIELD + ".anchor " + echo(anchor) + " " + problem + "; " + _ANCHOR_REMEDY + "."
            )
            anchor = None
    return findings, path, anchor


def _derived_finding(path, derived_paths, echo):
    """The sentence for a `path` that `metadata.prototypeDerived` lists, or None.

    `derived_paths` is the document's value as it stands: anything but a list
    lists nothing, so a tasks file without the key validates as it always did.
    """
    if not isinstance(derived_paths, list):
        return None
    listed = {os.path.normpath(entry) for entry in derived_paths if isinstance(entry, str) and entry}
    if os.path.normpath(path) not in listed:
        return None
    return (
        FIELD + ".path " + echo(path) + " is a derived prototype (listed in "
        "metadata.prototypeDerived); name the screen of the original prototype it derives from."
    )


def prototype_view_findings(story, prototype_paths, project_root, derived_paths=None):
    """One sentence per defect of a story's `verification.prototypeView`; []
    when the key is absent (or the story has no verification object).

    `prototype_paths` is `metadata.prototypePaths` as the document holds it: an
    absent, empty or non-list value refuses every path. `project_root` is the
    directory those entries are relative to. The offending value is echoed
    through tasks._path_echo and never repaired. A path outside the project is
    never opened. `derived_paths` is `metadata.prototypeDerived` and defaults to
    None, which refuses nothing, so a caller that predates it is unchanged.
    """
    # The two helpers come from tasks.py inside the body, as story_merge.py does
    # for the same module: tasks.py imports this file lazily, so a top-level
    # import would be a cycle, and the confinement rule stays decided in one
    # place instead of being copied here.
    from tasks import _path_echo, confined_spec_path

    verification = story.get("verification") if isinstance(story, dict) else None
    if not isinstance(verification, dict) or "prototypeView" not in verification:
        return []
    findings, path, anchor = _shape_findings(verification["prototypeView"], _path_echo)
    if path is None:
        return findings

    listed = prototype_paths if isinstance(prototype_paths, list) else []
    if path not in listed:
        findings.append(
            FIELD + ".path " + _path_echo(path) + " is not an entry of metadata.prototypePaths."
        )
    derived = _derived_finding(path, derived_paths, _path_echo)
    if derived is not None:
        findings.append(derived)
    resolved, inside = confined_spec_path(project_root, path)
    if not inside:
        findings.append(FIELD + ".path " + _path_echo(path) + " escapes the project root.")
    elif not os.path.isfile(resolved):
        findings.append(FIELD + ".path " + _path_echo(path) + " does not exist.")
    elif anchor is not None:
        kind, name = split_anchor(anchor)
        if not anchor_resolves(resolved, kind, name):
            findings.append(
                FIELD + ".anchor " + _path_echo(anchor) + " selects no slice of "
                + _path_echo(path) + "; " + _ANCHOR_REMEDY + "."
            )
    return findings
