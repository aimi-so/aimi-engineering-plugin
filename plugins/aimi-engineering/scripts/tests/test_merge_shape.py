"""Tests for `merge-shape`, `archive-stale-tasks` and the validate-staging project check.

All three answer from scripts/story_merge.py through aimi-cli.sh. The tmp_path
root is not a git repository, so every case here runs in the non-git layout
unless it runs `git init` first.

The one thing worth pinning twice is that merge-shape and archive-stale-tasks
read the same list: stale_tasks_files is the only lister, and
test_both_verbs_agree_on_the_same_directory runs them over one directory.
"""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import story_merge as SM  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(os.path.dirname(HERE), "aimi-cli.sh")

OUT = ".aimi/tasks/feat-tasks.json"


def _story(title, project=None):
    story = {
        "title": title,
        "description": "d",
        "acceptanceCriteria": ["a"],
        "priority": 1,
        "implementation": {"files": ["a.txt"], "symbols": {}},
        "verification": {"strategy": "test"},
    }
    if project is not None:
        story["project"] = project
    return story


def _root(tmp_path, stories, git=False, outline=None):
    """A root holding .aimi/stg with one staged file per story, plus audit-result.json."""
    root = str(tmp_path)
    if git:
        subprocess.run(["git", "init", "-q", root], check=True)
    stg = os.path.join(root, ".aimi", "stg")
    os.makedirs(stg, exist_ok=True)
    os.makedirs(os.path.join(root, ".aimi", "tasks"), exist_ok=True)
    for index, story in enumerate(stories, 1):
        with open(os.path.join(stg, "%02d-s.json" % index), "w", encoding="utf-8") as handle:
            json.dump(story, handle)
    if outline is not None:
        with open(os.path.join(stg, "outline.json"), "w", encoding="utf-8") as handle:
            json.dump(outline, handle)
    return root


def _cli(root, verb, args):
    return subprocess.run(
        ["bash", CLI, verb] + args,
        cwd=root,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _tasks_file(root, name, statuses, split_group=False, lock=False):
    path = os.path.join(root, ".aimi", "tasks", name)
    metadata = {"title": "t"}
    if split_group:
        metadata["splitGroup"] = {"total": 2, "index": 1}
    document = {
        "schemaVersion": "3.3",
        "metadata": metadata,
        "userStories": [{"id": "US-%03d" % i, "status": s} for i, s in enumerate(statuses, 1)],
    }
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(document, handle)
    if lock:
        with open(path + ".lock", "w", encoding="utf-8") as handle:
            handle.write("")
    return path


def _shape(root, extra=()):
    proc = _cli(root, "merge-shape", ["--staging-dir", ".aimi/stg", "--output", OUT] + list(extra))
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def _tree(root):
    found = []
    for base, _dirs, names in os.walk(root):
        for name in names:
            found.append(os.path.relpath(os.path.join(base, name), root))
    return sorted(found)


def test_merge_shape_reports_projects_split_and_collapse(tmp_path):
    root = _root(tmp_path, [_story("a", "api/"), _story("b", "api")])
    before = _tree(root)
    shape = _shape(root)
    assert shape["rootIsGit"] is False
    assert shape["projects"] == ["api"]
    assert shape["collapse"] is True and shape["split"] is False
    assert shape["stale"] == []
    assert _tree(root) == before, "merge-shape wrote something"


def test_merge_shape_counts_two_repositories_as_a_split(tmp_path):
    root = _root(tmp_path, [_story("a", "api"), _story("b", "web/")])
    shape = _shape(root)
    assert shape["projects"] == ["api", "web"]
    assert shape["split"] is True and shape["collapse"] is False


def test_merge_shape_never_counts_dot_as_a_repository_in_a_non_git_root(tmp_path):
    root = _root(tmp_path, [_story("a", "."), _story("b", "api")])
    shape = _shape(root)
    assert shape["projects"] == ["api"]


def test_merge_shape_keeps_dot_and_the_pair_in_a_git_root(tmp_path):
    root = _root(tmp_path, [_story("a", "api"), _story("b", "api")], git=True)
    shape = _shape(root)
    assert shape["rootIsGit"] is True
    assert shape["projects"] == ["api"]
    assert shape["collapse"] is False and shape["split"] is True


def test_merge_shape_lists_stale_files_with_counts(tmp_path):
    root = _root(tmp_path, [_story("a", "api"), _story("b", "web")])
    _tasks_file(root, "feat-frontend-tasks.json", ["completed", "pending"])
    _tasks_file(root, "feat-backend-tasks.json", ["completed"])
    _tasks_file(root, "feat-web-tasks.json", ["pending", "pending", "completed"], split_group=True)
    _tasks_file(root, "feat-notes-tasks.json", ["completed"])  # no splitGroup: another plan's
    _tasks_file(root, "feat-tasks.json", ["completed"])
    _tasks_file(root, "other-tasks.json", ["completed"])
    with open(os.path.join(root, ".aimi", "tasks", "feat-api-tasks.json"), "w", encoding="utf-8") as handle:
        handle.write("{not json")
    shape = _shape(root)
    assert shape["split"] is True
    by_name = {os.path.basename(e["path"]): e for e in shape["stale"]}
    assert set(by_name) == {
        "feat-backend-tasks.json",
        "feat-frontend-tasks.json",
        "feat-tasks.json",
        "feat-web-tasks.json",
        "feat-api-tasks.json",
    }
    assert (by_name["feat-frontend-tasks.json"]["stories"], by_name["feat-frontend-tasks.json"]["completed"]) == (2, 1)
    assert (by_name["feat-web-tasks.json"]["stories"], by_name["feat-web-tasks.json"]["completed"]) == (3, 1)
    assert (by_name["feat-api-tasks.json"]["stories"], by_name["feat-api-tasks.json"]["completed"]) == (None, None)


def test_merge_shape_leaves_the_single_file_out_when_the_shape_is_not_a_split(tmp_path):
    root = _root(tmp_path, [_story("a", "api"), _story("b", "api")])
    _tasks_file(root, "feat-tasks.json", ["completed"])
    _tasks_file(root, "feat-backend-tasks.json", ["pending"])
    shape = _shape(root)
    assert shape["split"] is False
    assert [os.path.basename(e["path"]) for e in shape["stale"]] == ["feat-backend-tasks.json"]


def test_archive_stale_tasks_moves_file_and_lock_without_overwriting(tmp_path):
    root = _root(tmp_path, [_story("a", "api"), _story("b", "api")])
    path = _tasks_file(root, "feat-backend-tasks.json", ["pending"], lock=True)
    archive = os.path.join(root, ".aimi", "archive")
    os.makedirs(archive)
    with open(os.path.join(archive, "feat-backend-tasks.json"), "w", encoding="utf-8") as handle:
        handle.write("earlier")
    proc = _cli(root, "archive-stale-tasks", ["--staging-dir", ".aimi/stg", "--output", OUT])
    assert proc.returncode == 0, proc.stderr
    archived = json.loads(proc.stdout)["archived"]
    assert not os.path.exists(path) and not os.path.exists(path + ".lock")
    with open(os.path.join(archive, "feat-backend-tasks.json"), encoding="utf-8") as handle:
        assert handle.read() == "earlier"
    assert len(archived) == 2
    for move in archived:
        assert os.path.isfile(move["to"]) and move["to"].startswith(archive)
    assert any(m["to"].endswith("feat-backend-tasks-2.json") for m in archived)


def test_archive_stale_tasks_path_restricts_the_move(tmp_path):
    root = _root(tmp_path, [_story("a", "api"), _story("b", "api")])
    keep = _tasks_file(root, "feat-frontend-tasks.json", ["pending"])
    move = _tasks_file(root, "feat-backend-tasks.json", ["pending"])
    proc = _cli(
        root, "archive-stale-tasks", ["--staging-dir", ".aimi/stg", "--output", OUT, "--path", move]
    )
    assert proc.returncode == 0, proc.stderr
    assert os.path.exists(keep) and not os.path.exists(move)


def test_archive_stale_tasks_refuses_an_unlisted_path(tmp_path):
    root = _root(tmp_path, [_story("a", "api"), _story("b", "api")])
    stale = _tasks_file(root, "feat-backend-tasks.json", ["pending"])
    other = _tasks_file(root, "other-tasks.json", ["pending"])
    before = _tree(root)
    proc = _cli(
        root,
        "archive-stale-tasks",
        ["--staging-dir", ".aimi/stg", "--output", OUT, "--path", stale, "--path", other],
    )
    assert proc.returncode == 1
    assert "other-tasks.json" in proc.stderr
    assert _tree(root) == before, "a refusal must move nothing"
    escaping = _cli(
        root, "archive-stale-tasks", ["--staging-dir", ".aimi/stg", "--output", OUT, "--path", "/etc/passwd"]
    )
    assert escaping.returncode == 1 and _tree(root) == before


def test_both_verbs_agree_on_the_same_directory(tmp_path):
    root = _root(tmp_path, [_story("a", "api"), _story("b", "web")])
    _tasks_file(root, "feat-frontend-tasks.json", ["pending"])
    _tasks_file(root, "feat-web-tasks.json", ["pending"], split_group=True)
    _tasks_file(root, "feat-tasks.json", ["completed"])
    _tasks_file(root, "feat-readme-tasks.json", ["completed"])
    listed = sorted(e["path"] for e in _shape(root)["stale"])
    proc = _cli(root, "archive-stale-tasks", ["--staging-dir", ".aimi/stg", "--output", OUT])
    assert proc.returncode == 0, proc.stderr
    moved = sorted(m["from"] for m in json.loads(proc.stdout)["archived"])
    assert moved == listed
    assert os.path.exists(os.path.join(root, ".aimi", "tasks", "feat-readme-tasks.json"))


def test_stale_tasks_files_is_the_only_lister(tmp_path):
    root = _root(tmp_path, [_story("a", "api")])
    _tasks_file(root, "feat-frontend-tasks.json", ["pending"])
    out = os.path.join(root, ".aimi", "tasks", "feat-tasks.json")
    assert [e["path"] for e in SM.stale_tasks_files(out, False)] == [
        os.path.join(root, ".aimi", "tasks", "feat-frontend-tasks.json")
    ]


def test_merge_shape_wrapper_refusals(tmp_path):
    root = _root(tmp_path, [_story("a", "api")])
    assert _cli(root, "merge-shape", []).returncode == 1
    unknown = _cli(root, "merge-shape", ["--staging-dir", ".aimi/stg", "--output", OUT, "--path", "x"])
    assert unknown.returncode == 1 and "unknown flag" in unknown.stderr
    escaping = _cli(root, "merge-shape", ["--staging-dir", "/tmp", "--output", OUT])
    assert escaping.returncode == 1


def _validate(root, outline_path=".aimi/stg/outline.json"):
    return _cli(root, "validate-staging", ["--staging-dir", ".aimi/stg", "--outline", outline_path])


def test_validate_staging_refuses_a_project_that_differs_from_its_entry(tmp_path):
    outline = [
        {"idx": "01", "title": "a", "project": "api/"},
        {"idx": "02", "title": "b", "project": "web"},
        {"idx": "03", "title": "c"},
    ]
    root = _root(
        tmp_path,
        [_story("a", "api"), _story("b", "api"), _story("c", "anything")],
        outline=outline,
    )
    proc = _validate(root)
    assert proc.returncode == 1, proc.stdout
    report = json.loads(proc.stdout)
    assert set(report) == {"02"}
    assert 'project "api"' in report["02"][0] and '"web"' in report["02"][0]


def test_validate_staging_reports_a_dot_project_only_in_a_non_git_root(tmp_path):
    outline = [{"idx": "01", "title": "a", "project": "."}]
    root = _root(tmp_path, [_story("a", ".")], outline=outline)
    report = json.loads(_validate(root).stdout)
    assert "not a repository" in report["01"][0]
    git_root = _root(tmp_path / "g", [_story("a", ".")], git=True, outline=outline)
    proc = _validate(git_root)
    assert proc.returncode == 0 and json.loads(proc.stdout) == {}


def test_project_mismatch_findings_unit():
    entry = {"project": "api"}
    assert SM.project_mismatch_findings(entry, {"project": "api/"}, None) == []
    assert SM.project_mismatch_findings(entry, {}, None) == []
    assert SM.project_mismatch_findings(entry, None, True) == []
    assert len(SM.project_mismatch_findings(entry, {"project": "web"}, None)) == 1
    assert len(SM.project_mismatch_findings({}, {"project": "web"}, None)) == 1
    assert SM.project_mismatch_findings({"project": "."}, None, None) == []
    assert SM.project_mismatch_findings({"project": "."}, None, True) == []
    assert len(SM.project_mismatch_findings({"project": "."}, None, False)) == 1
