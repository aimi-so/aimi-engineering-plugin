"""Tests for the original/derived split of a plan's prototypes.

A brainstorm marks a reskin or generated rebuild `role: visual`; the original it
derives from is the structure reference. `/aimi:plan` records the derived paths
as `metadata.prototypeDerived`, `validate-tasks` refuses a
`verification.prototypeView` that names one, an original over the inline cap is
kept as a path and sliced per screen instead of dropped, and the screens offered
to an expander come from originals only.

The code half runs `prototype_view_findings` and `validate-tasks` against a
throwaway project. The command half reads one file as text, and only the part it
names, so a sentence elsewhere cannot satisfy or break it.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
CLI = os.path.join(SCRIPTS, "aimi-cli.sh")
sys.path.insert(0, SCRIPTS)

import prototype_view as PV  # noqa: E402

PLUGIN = Path(SCRIPTS).parent
PLAN = PLUGIN / "commands" / "references" / "plan"
ORIGINAL = ".aimi/sources/kit/original.html"
DERIVED = ".aimi/sources/kit/reskin.html"
HTML = '<!doctype html><html><body><section data-view="home"><h1>Home</h1></section></body></html>\n'


@pytest.fixture
def project(tmp_path):
    root = os.path.realpath(str(tmp_path / "proj"))
    os.makedirs(os.path.join(root, ".aimi", "tasks"))
    os.makedirs(os.path.join(root, ".aimi", "sources", "kit"))
    for rel in (ORIGINAL, DERIVED):
        with open(os.path.join(root, rel), "w", encoding="utf-8") as handle:
            handle.write(HTML)
    return root


def _story(path, story_id="US-001"):
    return {
        "id": story_id, "title": "Screen " + story_id, "description": "As a user, I want it.",
        "acceptanceCriteria": ["um criterio sem ancora nenhuma"], "status": "pending",
        "priority": 1, "dependsOn": [], "wave": 1,
        "verification": {
            "strategy": "visual", "status": "pending",
            "prototypeView": {"path": path, "anchor": "view:home"},
        },
    }


def _validate(project, stories, derived="__absent__"):
    metadata = {
        "branchName": "ref/corpus", "maxConcurrency": 1,
        "prototypePaths": [ORIGINAL, DERIVED],
    }
    if derived != "__absent__":
        metadata["prototypeDerived"] = derived
    document = {"schemaVersion": "3.3", "metadata": metadata, "userStories": stories}
    path = os.path.join(project, ".aimi", "tasks", "2020-01-01-corpus-tasks.json")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(document, ensure_ascii=False) + "\n")
    env = dict(os.environ)
    env.pop("AIMI_DEV_DIR", None)
    return subprocess.run(
        ["bash", CLI, "validate-tasks"], cwd=project, capture_output=True, text=True, env=env
    )


def _flat(text):
    return " ".join(text.split())


def _read(name):
    return _flat((PLAN / name).read_text(encoding="utf-8"))


# ------------------------------------------------------------ the refusal


def test_derived_path_is_refused(project):
    story = _story(DERIVED)
    found = PV.prototype_view_findings(story, [ORIGINAL, DERIVED], project, [DERIVED])
    assert len(found) == 1, found
    assert found[0].startswith(PV.FIELD + ".path ")
    assert "derived prototype" in found[0]
    assert PV.FIELD in found[0]

    # The original beside it, and every caller that predates the argument.
    assert PV.prototype_view_findings(_story(ORIGINAL), [ORIGINAL, DERIVED], project, [DERIVED]) == []
    assert PV.prototype_view_findings(story, [ORIGINAL, DERIVED], project) == []
    assert PV.prototype_view_findings(story, [ORIGINAL, DERIVED], project, None) == []
    assert PV.prototype_view_findings(story, [ORIGINAL, DERIVED], project, []) == []
    assert PV.prototype_view_findings(story, [ORIGINAL, DERIVED], project, "not a list") == []

    # A spelling of the same path is still that path.
    spelled = "./" + DERIVED
    assert any(
        "derived prototype" in line
        for line in PV.prototype_view_findings(_story(spelled), [spelled], project, [DERIVED])
    )

    # The whole path through validate-tasks.
    proc = _validate(project, [_story(DERIVED, "US-001"), _story(ORIGINAL, "US-002")], [DERIVED])
    assert proc.returncode == 1, proc.stdout + proc.stderr
    errors = json.loads(proc.stdout)["errors"]
    mine = [line for line in errors if "derived prototype" in line]
    assert len(mine) == 1 and ": US-001: " in mine[0] and PV.FIELD in mine[0], errors
    assert not any(": US-002: " in line for line in errors), errors

    # Without the key the same document validates as before.
    proc = _validate(project, [_story(DERIVED, "US-001"), _story(ORIGINAL, "US-002")])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout == '{"valid": true, "errors": []}\n'


# ------------------------------------------------------------ Phase 0 cap


def test_cap_keeps_original_in_paths():
    text = _read("phase-0-brainstorm-reuse.md")
    start = text.index("6. **Aggregate size cap")
    step = text[start:text.index("### Reuse Brainstorm Research")]
    assert "**Pass 1 — derived blocks first.**" in step
    assert "`reason` is the literal string `aggregate-cap`" in step
    assert step.index("Pass 1") < step.index("Pass 2")
    assert "**Pass 2 — an original leaves the inline blocks only.**" in step
    assert "nothing is written to `prototypeDropped` for it" in step
    assert "it stays in `resolvedPrototypePaths`" in step
    assert "Phase 3d slices it per outline entry" in step
    assert "never truncates one" in step
    assert "an original that Pass 2 took out of the inline blocks is still collected here" in step

    reuse = _read("phase-3d-prototype-blocks.md")
    degradation = reuse[reuse.index("**No-anchor degradation.**"):]
    degradation = degradation[:degradation.index("### Per-Entry Prototype View Index")]
    assert "listed in `prototypeOver" in degradation
    assert "nothing is inlined for it in any expander prompt" in degradation
    assert "only its path" in degradation
    assert "`reason` the literal string `no-view-anchors`" in degradation


# ------------------------------------------------------------ Phase 4


def test_derived_key_is_shared_and_omitted_when_empty():
    context = (PLAN / "phase-4-metadata-context.md").read_text(encoding="utf-8")
    bullet = next(
        _flat(line) for line in context.splitlines() if line.startswith("- **prototypeDerived**")
    )
    assert "metadata.prototypeDerived" in bullet
    assert "never `[]`, never `null`" in bullet
    assert "byte-identically to every `SPLIT_FILES` file" in bullet
    assert "`prototypeDerived`, `prototypeHandoffPaths`" in _flat(context)

    schema = (PLAN / "phase-4-schema-v33.md").read_text(encoding="utf-8")
    line = next(_flat(x) for x in schema.splitlines() if x.lstrip().startswith('"prototypeDerived"'))
    assert "never [] and never null" in line
    assert "every file of a split" in line

    brainstorm = _read("phase-0-brainstorm-reuse.md")
    assert "`role: visual`" in brainstorm and "A brainstorm with no `role` anywhere" in brainstorm
    assert "yields an empty list" in brainstorm


# ------------------------------------------------------------ Phase 3d


def test_index_and_staging_paths_exclude_derived():
    blocks = _read("phase-3d-prototype-blocks.md")
    assert "Define `resolvedOriginalHtmlPaths` as `resolvedPrototypeHtmlPaths` without the entries of `prototypeDerived`" in blocks
    index = blocks[blocks.index("### Per-Entry Prototype View Index Block Preparation"):]
    assert "also in `resolvedOriginalHtmlPaths`" in index
    assert "A derived prototype contributes nothing" in index

    retry = _read("phase-3d-validate-retry.md")
    start = retry.index("2b. ")
    step = retry[start:]
    assert "add one `--prototype-path` per entry of it" in step
    assert "`resolvedOriginalHtmlPaths`" in step
    assert "A derived prototype is never passed" in step
    assert "`resolvedPrototypeHtmlPaths`" not in step[:step.index("--prototype-path")]
