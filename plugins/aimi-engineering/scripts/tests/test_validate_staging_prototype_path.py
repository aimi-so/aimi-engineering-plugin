"""Tests for `validate-staging --prototype-path`.

Driven through aimi-cli.sh against throwaway roots under tmp_path, with the
prototype HTML written there. The flag is repeatable, confined to the project
and optional: without it the report is what it always was.
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
CLI = os.path.join(SCRIPTS, "aimi-cli.sh")

ANCHORED = "p/anchored.html"
BARE = "p/bare.html"
ANCHORED_HTML = (
    "<html><body>"
    '<section data-view="checkout"><h2>Checkout</h2></section>'
    "</body></html>"
)
BARE_HTML = "<html><body><p>nothing to name</p></body></html>"
VIEW = {"path": ANCHORED, "anchor": "view:checkout"}


def _story(strategy, view=None, absent=False):
    verification = {"strategy": strategy, "status": "pending"}
    if not absent and view is not None:
        verification["prototypeView"] = view
    return {
        "title": "t",
        "description": "d",
        "acceptanceCriteria": ["a"],
        "priority": 1,
        "implementation": {"files": ["a.txt"], "symbols": {}},
        "verification": verification,
    }


def _root(tmp_path, stories):
    root = str(tmp_path)
    stg = os.path.join(root, ".aimi", "stg")
    os.makedirs(stg, exist_ok=True)
    os.makedirs(os.path.join(root, "p"), exist_ok=True)
    with open(os.path.join(root, ANCHORED), "w", encoding="utf-8") as handle:
        handle.write(ANCHORED_HTML)
    with open(os.path.join(root, BARE), "w", encoding="utf-8") as handle:
        handle.write(BARE_HTML)
    for index, story in enumerate(stories, 1):
        with open(os.path.join(stg, "%02d-s.json" % index), "w", encoding="utf-8") as handle:
            json.dump(story, handle)
    return root


def _run(root, *extra):
    return subprocess.run(
        ["bash", CLI, "validate-staging", "--staging-dir", ".aimi/stg"] + list(extra),
        cwd=root,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _flags(*paths):
    out = []
    for path in paths:
        out += ["--prototype-path", path]
    return out


def test_visual_story_without_prototype_view_is_reported(tmp_path):
    root = _root(tmp_path, [_story("visual")])
    result = _run(root, *_flags(ANCHORED))
    assert result.returncode == 1, result.stderr
    report = json.loads(result.stdout)
    assert list(report) == ["01"]
    assert len(report["01"]) == 1
    assert "verification.prototypeView" in report["01"][0]
    assert ANCHORED in report["01"][0]


def test_present_prototype_view_is_resolved(tmp_path):
    root = _root(tmp_path, [_story("visual", VIEW)])
    result = _run(root, *_flags(ANCHORED))
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout) == {}


def test_unresolvable_prototype_view_is_reported(tmp_path):
    bad = {"path": ANCHORED, "anchor": "view:nowhere"}
    root = _root(tmp_path, [_story("visual", bad), _story("visual", {"path": "p/other.html", "anchor": "view:x"})])
    result = _run(root, *_flags(ANCHORED))
    assert result.returncode == 1
    report = json.loads(result.stdout)
    assert sorted(report) == ["01", "02"]
    assert "selects no slice" in report["01"][0]
    assert "is not an entry of metadata.prototypePaths" in " ".join(report["02"])


def test_non_visual_story_draws_no_finding(tmp_path):
    root = _root(tmp_path, [_story("test"), _story("api")])
    result = _run(root, *_flags(ANCHORED))
    assert result.returncode == 0, result.stdout
    assert json.loads(result.stdout) == {}


def test_no_flag_leaves_report_unchanged(tmp_path):
    root = _root(tmp_path, [_story("visual"), _story("visual", {"path": "x", "anchor": "bad"})])
    result = _run(root)
    assert result.returncode == 0, result.stdout
    assert json.loads(result.stdout) == {}


def test_prototype_view_module_is_not_imported_without_the_flag(tmp_path):
    root = _root(tmp_path, [_story("visual")])
    if SCRIPTS not in sys.path:
        sys.path.insert(0, SCRIPTS)
    import story_merge as SM
    sys.modules.pop("prototype_view", None)
    stg = os.path.join(root, ".aimi", "stg")
    assert SM.validate_staging(stg) == {}
    assert SM.validate_staging(stg, None, None, None) == {}
    assert SM.validate_staging(stg, None, None, []) == {}
    assert "prototype_view" not in sys.modules


def test_prototype_without_any_anchor_reports_nothing(tmp_path):
    root = _root(tmp_path, [_story("visual")])
    result = _run(root, *_flags(BARE))
    assert result.returncode == 0, result.stdout
    assert json.loads(result.stdout) == {}


def test_one_anchored_file_among_several_is_enough(tmp_path):
    root = _root(tmp_path, [_story("visual")])
    result = _run(root, *_flags(BARE, ANCHORED))
    assert result.returncode == 1
    report = json.loads(result.stdout)
    assert BARE in report["01"][0] and ANCHORED in report["01"][0]


def test_flag_without_value_exits_1(tmp_path):
    root = _root(tmp_path, [_story("visual")])
    result = _run(root, "--prototype-path")
    assert result.returncode == 1
    assert "--prototype-path needs a value" in result.stderr
    assert "usage:" in result.stderr


def test_flag_value_outside_the_project_is_refused_before_python(tmp_path):
    root = _root(tmp_path, [_story("visual")])
    result = _run(root, "--prototype-path", "../outside.html")
    assert result.returncode == 1
    assert "escapes project root" in result.stderr
    assert result.stdout == ""


def test_findings_are_sanitized(tmp_path):
    hostile = {"path": "p/`id`$(x).html", "anchor": "view:a"}
    root = _root(tmp_path, [_story("visual", hostile)])
    result = _run(root, *_flags(ANCHORED))
    assert result.returncode == 1
    assert "`" not in result.stdout and "$(" not in result.stdout


def test_helper_is_called_by_validate_staging_alone():
    callers = []
    for name in sorted(os.listdir(SCRIPTS)):
        if not name.endswith((".py", ".sh")):
            continue
        with open(os.path.join(SCRIPTS, name), encoding="utf-8") as handle:
            if "prototype_view_staging_findings(" in handle.read():
                callers.append(name)
    assert callers == ["story_merge.py"]
