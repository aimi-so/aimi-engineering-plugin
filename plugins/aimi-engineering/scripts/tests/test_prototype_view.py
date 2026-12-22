"""Tests for scripts/prototype_view.py and validate-tasks R31
(`verification.prototypeView`), against throwaway projects whose prototype HTML is
written under tmp_path."""

import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
CLI = os.path.join(SCRIPTS, "aimi-cli.sh")
sys.path.insert(0, SCRIPTS)

import prototype_view as PV  # noqa: E402
import tasks as T  # noqa: E402

PROTO = ".aimi/sources/kit/app.html"
OTHER = ".aimi/sources/kit/other.html"

# A data-view section, two id containers, a tab panel named by aria-label, and
# h1-h3 headings. The two awk-visible views are `home` and `Settings`; `split` has
# its attribute on a line of its own and `two words` is written with two spaces,
# which are the two ways the parser lists a view the awk scan cannot cut.
HTML = """<!doctype html>
<html><body>
<section data-view="home">
  <h1>Welcome   home</h1>
  <div id="hero"><p>hero</p></div>
</section>
<section data-view="Settings">
  <h2>Preferences</h2>
  <div id="prefs"><p>prefs</p></div>
</section>
<section
  data-view="split"><p>split</p></section>
<section data-view="two  words"><p>two</p></section>
<div role="tabpanel" aria-label="Audit log"><p>audit</p></div>
<h2>Footer notes</h2>
<p>last</p>
</body></html>
"""


@pytest.fixture
def project(tmp_path):
    root = os.path.realpath(str(tmp_path / "proj"))
    os.makedirs(os.path.join(root, ".aimi", "tasks"))
    os.makedirs(os.path.join(root, ".aimi", "sources", "kit"))
    with open(os.path.join(root, PROTO), "w", encoding="utf-8") as handle:
        handle.write(HTML)
    return root


def story(view="__absent__", strategy="visual", story_id="US-001"):
    verification = {"strategy": strategy, "status": "pending"}
    if view != "__absent__":
        verification["prototypeView"] = view
    return {"id": story_id, "title": "Screen", "verification": verification}


def findings(project, view, paths=(PROTO,)):
    return PV.prototype_view_findings(story(view), paths if not isinstance(paths, tuple) else list(paths), project)


# ---------------------------------------------------------------- absent key


def test_absent_key_draws_no_finding(project):
    assert PV.prototype_view_findings(story(), [PROTO], project) == []
    assert PV.prototype_view_findings(story(), None, project) == []
    assert PV.prototype_view_findings({"id": "US-001"}, [PROTO], project) == []
    assert PV.prototype_view_findings({"verification": "visual"}, [PROTO], project) == []


@pytest.mark.parametrize("anchor", ["view:home", "id:hero", "heading:Preferences", "tab:Audit log"])
def test_a_resolvable_value_draws_no_finding(project, anchor):
    assert findings(project, {"path": PROTO, "anchor": anchor}) == []


def test_split_anchor_reads_the_kind_and_keeps_the_name_whole():
    assert PV.split_anchor("view:a:b") == ("view", "a:b")
    assert PV.split_anchor("id:hero") == ("id", "hero")
    assert PV.split_anchor("tab: x ") == ("tab", " x ")
    assert PV.split_anchor("heading:") == ("heading", "")
    for bad in ("hero", "section:hero", "ID:hero", "", None, 3):
        assert PV.split_anchor(bad) is None


# ---------------------------------------------------------------- shape rules


@pytest.mark.parametrize("value", [None, [], "view:home", 3, True])
def test_a_present_non_object_is_one_whole_field_finding(project, value):
    found = findings(project, value)
    assert len(found) == 1
    assert found[0].startswith(PV.FIELD + " is not an object (value: ")


@pytest.mark.parametrize(
    "value, needle",
    [
        ({"anchor": "view:home"}, "verification.prototypeView.path is not a non-empty string"),
        ({"path": "", "anchor": "view:home"}, "verification.prototypeView.path is not a non-empty string"),
        ({"path": 3, "anchor": "view:home"}, "verification.prototypeView.path is not a non-empty string"),
        ({"path": PROTO}, "verification.prototypeView.anchor is not a non-empty string"),
        ({"path": PROTO, "anchor": ""}, "verification.prototypeView.anchor is not a non-empty string"),
        ({"path": PROTO, "anchor": None}, "verification.prototypeView.anchor is not a non-empty string"),
        ({"path": PROTO, "anchor": "home"}, "is not <kind>:<name>"),
        ({"path": PROTO, "anchor": "section:home"}, "is not <kind>:<name>"),
        ({"path": PROTO, "anchor": "view:"}, "has an empty name"),
        ({"path": PROTO, "anchor": "id:   "}, "has an empty name"),
        ({"path": PROTO, "anchor": "view:ho\nme"}, "has a newline in its name"),
        ({"path": PROTO, "anchor": "view:ho\rme"}, "has a newline in its name"),
        ({"path": PROTO, "anchor": "view:ho$me"}, "has a name with the character $"),
        ({"path": PROTO, "anchor": "view:ho`me"}, "has a name with the character `"),
        ({"path": PROTO, "anchor": 'view:ho"me'}, 'has a name with the character "'),
        ({"path": PROTO, "anchor": "view:ho\\me"}, "has a name with the character \\"),
    ],
)
def test_each_shape_rule_draws_one_finding(project, value, needle):
    found = findings(project, value)
    assert len(found) == 1, found
    assert found[0].startswith(PV.FIELD), found
    assert needle in found[0], found


def test_an_unexpected_key_is_one_finding_per_key(project):
    value = {"path": PROTO, "anchor": "view:home", "extra": 1, "more": 2}
    found = findings(project, value)
    assert len(found) == 2
    assert all("unexpected key" in line and line.startswith(PV.FIELD) for line in found)
    assert "extra" in found[0] and "more" in found[1]


def test_a_malformed_path_and_a_malformed_anchor_are_both_reported(project):
    found = findings(project, {"path": "", "anchor": "nope"})
    assert len(found) == 2
    assert ".path " in found[0] and ".anchor " in found[1]


def test_the_offending_value_is_echoed_safely_and_never_repaired(project):
    found = findings(project, {"path": PROTO, "anchor": "view:x`$(rm -rf)`"})
    assert len(found) == 1
    assert "`" not in found[0].split("anchor ", 1)[1].split(" has ")[0]
    assert "$(" not in found[0]


# ----------------------------------------------------------- resolution rules


def test_each_resolution_rule_draws_one_finding(project):
    # Not an entry of metadata.prototypePaths (an absent or empty list refuses all).
    for paths in ([], [OTHER], None, "x"):
        found = findings(project, {"path": PROTO, "anchor": "view:home"}, paths)
        assert len(found) == 1, (paths, found)
        assert "is not an entry of metadata.prototypePaths" in found[0]
        assert PROTO in found[0]
    # Escapes the project root (never opened).
    found = findings(project, {"path": "../outside.html", "anchor": "view:home"}, ["../outside.html"])
    assert len(found) == 1 and "escapes the project root" in found[0], found
    # The file is not there.
    found = findings(project, {"path": OTHER, "anchor": "view:home"}, [OTHER])
    assert len(found) == 1 and "does not exist" in found[0] and OTHER in found[0], found
    # The anchor selects no slice.
    found = findings(project, {"path": PROTO, "anchor": "view:nowhere"})
    assert len(found) == 1 and "selects no slice of" in found[0], found
    assert "view:nowhere" in found[0] and PROTO in found[0]


def test_a_symlink_out_of_the_project_is_an_escape(project, tmp_path):
    outside = tmp_path / "outside.html"
    outside.write_text(HTML, encoding="utf-8")
    link = os.path.join(project, ".aimi", "sources", "kit", "link.html")
    os.symlink(str(outside), link)
    rel = ".aimi/sources/kit/link.html"
    found = findings(project, {"path": rel, "anchor": "view:home"}, [rel])
    assert len(found) == 1 and "escapes the project root" in found[0], found


def test_a_path_that_is_not_listed_and_not_there_draws_both_findings(project):
    found = findings(project, {"path": OTHER, "anchor": "view:home"}, [])
    assert len(found) == 2
    assert "not an entry of metadata.prototypePaths" in found[0]
    assert "does not exist" in found[1]


def test_the_anchor_is_matched_exact_then_case_folded(project):
    assert findings(project, {"path": PROTO, "anchor": "id:HERO"}) == []
    assert findings(project, {"path": PROTO, "anchor": "heading:preferences"}) == []
    assert findings(project, {"path": PROTO, "anchor": "view:SETTINGS"}) == []
    assert findings(project, {"path": PROTO, "anchor": "view:settings"}) == []


# ------------------------------------------- parity with extract-prototype-sections


def _cli(project, *args):
    env = dict(os.environ)
    env.pop("AIMI_DEV_DIR", None)
    return subprocess.run(["bash", CLI, *args], cwd=project, capture_output=True, text=True, env=env)


def _slice_printed(project, path, anchor):
    proc = _cli(project, "extract-prototype-sections", path, "--anchors", anchor)
    return proc.returncode == 0 and proc.stdout != ""


def test_an_anchor_resolves_iff_extract_prototype_sections_prints_a_slice(project):
    index = _cli(project, "index-prototype-anchors", PROTO)
    assert index.returncode == 0, index.stderr
    lines = index.stdout.splitlines()
    kinds = {line.split(":", 1)[0] for line in lines}
    assert kinds == {"view", "id", "tab", "heading"}, lines
    # Every line the index prints, the case variants of it, and names that exist
    # nowhere, so both outcomes are compared for each of the four kinds.
    probes = list(lines)
    probes += [line.split(":", 1)[0] + ":" + line.split(":", 1)[1].upper() for line in lines]
    probes += [line.split(":", 1)[0] + ":" + line.split(":", 1)[1].lower() for line in lines]
    probes += ["view:nowhere", "id:nowhere", "tab:nowhere", "heading:nowhere"]
    # The two views the parser lists and the awk scan cannot cut.
    assert "view:split" in lines and "view:two words" in lines
    seen = {True: 0, False: 0}
    for anchor in dict.fromkeys(probes):
        kind, name = anchor.split(":", 1)
        printed = _slice_printed(project, PROTO, anchor)
        resolved = PV.anchor_resolves(os.path.join(project, PROTO), kind, name)
        assert resolved == printed, (anchor, resolved, printed)
        seen[printed] += 1
    assert seen[True] >= 8 and seen[False] >= 4, seen
    # The two named above are refused, and the validator says so.
    for name in ("split", "two words"):
        found = findings(project, {"path": PROTO, "anchor": "view:" + name})
        assert len(found) == 1 and "selects no slice of" in found[0], found


def test_the_name_is_trimmed_the_way_the_cli_trims_it(project):
    path = os.path.join(project, PROTO)
    assert PV.anchor_resolves(path, "id", "  hero  ") is True
    assert _slice_printed(project, PROTO, "id:  hero  ") is True
    assert PV.anchor_resolves(path, "id", "   ") is False


# ---------------------------------------------------------------- validate-tasks


def _document(stories, prototype_paths=(PROTO,)):
    metadata = {"branchName": "ref/corpus", "maxConcurrency": 1}
    if prototype_paths is not None:
        metadata["prototypePaths"] = list(prototype_paths)
    return {"schemaVersion": "3.3", "metadata": metadata, "userStories": stories}


def _task_story(story_id, view="__absent__", strategy="visual"):
    return {
        "id": story_id, "title": "Story " + story_id, "description": "As a user, I want it.",
        "acceptanceCriteria": ["um criterio sem ancora nenhuma"], "status": "pending",
        "priority": 1, "dependsOn": [], "wave": 1,
        "verification": story(view, strategy, story_id)["verification"],
    }


def _validate(project, document):
    path = os.path.join(project, ".aimi", "tasks", "2020-01-01-corpus-tasks.json")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(document, ensure_ascii=False) + "\n")
    return _cli(project, "validate-tasks")


def test_validate_tasks_refuses_and_warns(project):
    good = {"path": PROTO, "anchor": "view:home"}
    proc = _validate(project, _document([_task_story("US-001", good)]))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout == '{"valid": true, "errors": []}\n'
    assert proc.stderr == ""

    bad = {"path": PROTO, "anchor": "view:nowhere", "extra": 1}
    proc = _validate(
        project,
        _document([_task_story("US-001", good), _task_story("US-002", bad), _task_story("US-003", "x")]),
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
    errors = json.loads(proc.stdout)["errors"]
    mine = [line for line in errors if PV.FIELD in line]
    assert len(mine) == 3, errors
    assert all(": US-002: " in line or ": US-003: " in line for line in mine)
    assert not any(": US-001: " in line for line in mine)
    assert sum(": US-002: " in line for line in mine) == 2

    # A visual story that names no screen, in a plan with prototypes: one warning.
    proc = _validate(project, _document([_task_story("US-001")]))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout == '{"valid": true, "errors": []}\n'
    warnings = [line for line in proc.stderr.splitlines() if PV.FIELD in line]
    assert len(warnings) == 1 and ": US-001: " in warnings[0], proc.stderr


@pytest.mark.parametrize(
    "stories, paths",
    [
        ([_task_story("US-001")], None),  # no prototype at all
        ([_task_story("US-001")], []),  # an empty list is no prototype
        ([_task_story("US-001", strategy="test")], (PROTO,)),  # not a visual story
    ],
)
def test_no_warning_without_a_visual_story_or_a_prototype(project, stories, paths):
    proc = _validate(project, _document(stories, paths))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert PV.FIELD not in proc.stderr


def test_prototype_view_is_not_imported_for_a_file_that_never_names_one(project):
    document = _document([_task_story("US-001")], None)
    warnings = []
    sys.modules.pop("prototype_view", None)
    try:
        docs = [document]
        T.validate_tasks(docs, "t.json", project, T.validate_tasks_metadata(docs[0]), warnings.append)
        assert "prototype_view" not in sys.modules
        # And with a prototype but no key, still nothing to import: only a warning.
        docs = [_document([_task_story("US-001")])]
        errors = T.validate_tasks(
            docs, "t.json", project, T.validate_tasks_metadata(docs[0]), warnings.append
        )
        assert "prototype_view" not in sys.modules
        assert all(PV.FIELD not in line for line in errors)
        assert len([line for line in warnings if PV.FIELD in line]) == 1
    finally:
        sys.modules["prototype_view"] = PV


def test_r31_is_appended_after_r30_and_calls_the_one_rule():
    import inspect

    source = inspect.getsource(T.validate_tasks)
    assert source.index("# R31 ") > source.index("# R30 ")
    assert source.count("prototype_view_findings(") == 1


# ------------------------------------------------------------------ story-merge


def test_story_merge_keeps_prototype_view(project):
    view = {"path": PROTO, "anchor": "heading:Preferences"}
    staged = {
        "title": "Settings screen",
        "description": "As a user, I want settings so that I can change them.",
        "acceptanceCriteria": ["Typecheck passes"],
        "priority": 1,
        "status": "pending",
        "dependsOn": [],
        "notes": "",
        "implementation": {
            "files": ["src/x.ts"], "approach": "Implement it", "verify": "tsc --noEmit", "symbols": {},
        },
        "verification": {"strategy": "visual", "expect": "the screen", "prototypeView": view},
    }
    staging = os.path.join(project, ".aimi", "stg")
    os.makedirs(staging)
    with open(os.path.join(staging, "01-settings.json"), "w", encoding="utf-8") as handle:
        json.dump(staged, handle)
    proc = _cli(
        project, "story-merge", "--staging-dir", ".aimi/stg", "--output", ".aimi/tasks/out-tasks.json"
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    with open(os.path.join(project, ".aimi", "tasks", "out-tasks.json"), encoding="utf-8") as handle:
        merged = json.load(handle)
    assert merged["userStories"][0]["verification"]["prototypeView"] == view
