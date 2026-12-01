"""Pairs 1 and 2 of `user-communication.md` § Before/After Pairs stay true.

Those two pairs are not authored prose. Each one cites a Before at a commit
(`<commit>:<repo-relative path>:<line>`, text that has since been rewritten)
and an After at a live location (`<repo-relative path>:<line>`, the `choice`
block the rewrite left in the tree). A documented fix that was never applied
is exactly what that arrangement rules out, so:

  * the After body must equal the live `choice` block that opens at its cited
    line, so drift between the example and the live question fails here;
  * the Before body must equal the text `git show <commit>:<path>` holds from
    its cited line, so the quoted old text can be re-read and never goes stale;
  * the two bodies must differ.

The pairs are located by their `### <n>.` number, never by heading wording, and
citations are matched by shape (hex:path:digits versus path:digits), never by
English text. The example fences keep an empty info string, so an example is
never counted as a live choice site by `test_choice_wording.py`.

The commands directory is read through `plan_text.commands_dir()`, which
honours the test-root override. The Before check needs git and the cited
commit in the clone; without either, only that check is skipped.
"""

import re
import subprocess
import textwrap

import pytest

import plan_text

PAIRS = (1, 2)
COMM_REL = "references/user-communication.md"
COMMANDS_PREFIX = "plugins/aimi-engineering/commands/"
REPO_ROOT = plan_text.ROOT.parents[1]

_BEFORE_SHAPE = re.compile(r"^([0-9a-f]{12,40}):(.+):([0-9]+)$")
_AFTER_SHAPE = re.compile(r"^([^:\s]+):([0-9]+)$")
_CITATION = re.compile(r"`([^`]+)`")


def _dedent(lines):
    return textwrap.dedent("\n".join(lines))


def _rules_text():
    return (plan_text.commands_dir() / COMM_REL).read_text(encoding="utf-8")


def pair_sections(rules_text):
    """{n: parsed pair} for pairs 1 and 2, or an error string under key n.

    A parsed pair is {"before": (citation, body lines), "after": (...),
    "findings": [...]}; the section is found by its `### <n>.` number.
    """
    pairs_section = plan_text.heading_slices(rules_text, r"^Before/After Pairs$")
    found = {}
    if not pairs_section:
        return {n: "no `## Before/After Pairs` section" for n in PAIRS}
    for n in PAIRS:
        slices = plan_text.heading_slices(pairs_section[0], r"^%d\.(\s|$)" % n)
        if len(slices) != 1:
            found[n] = "pair %d: expected one `### %d.` heading, found %d" % (n, n, len(slices))
            continue
        pair = {"findings": []}
        label = None
        current = None
        current_label = None
        for line, state in plan_text._scan(slices[0]):
            if state == "text":
                stripped = line.strip()
                if stripped.startswith("Before:"):
                    label = ("before", stripped)
                elif stripped.startswith("After:"):
                    label = ("after", stripped)
            elif state == "open":
                current = []
                current_label = label
                info = plan_text._FENCE_OPEN.match(line).group(2).strip()
                if info:
                    pair["findings"].append(
                        "pair %d: example fence has info string `%s`; it must be empty" % (n, info)
                    )
            elif state == "body":
                current.append(line)
            elif state == "close" and current_label is not None:
                kind, label_line = current_label
                cited = _CITATION.search(label_line)
                pair[kind] = (cited.group(1) if cited else None, current)
        for kind in ("before", "after"):
            if kind not in pair:
                pair["findings"].append("pair %d: no %s block" % (n, kind))
            elif pair[kind][0] is None:
                pair["findings"].append("pair %d: %s has no backticked citation" % (n, kind))
        found[n] = pair
    return found


def check_after(corpus, rules_text):
    """Findings for the After side of pairs 1 and 2 against the live `corpus`.

    `corpus` is {path relative to commands/: text}, as `plan_text.load_corpus`
    returns it, so a caller can hand in a mutated copy.
    """
    findings = []
    parsed = pair_sections(rules_text)
    for n in PAIRS:
        pair = parsed[n]
        if isinstance(pair, str):
            findings.append(pair)
            continue
        findings.extend(pair["findings"])
        if "after" not in pair or pair["after"][0] is None:
            continue
        citation, after_lines = pair["after"]
        shape = _AFTER_SHAPE.match(citation)
        if not shape:
            findings.append("pair %d: After citation `%s` is not <path>:<line>" % (n, citation))
            continue
        path, line = shape.group(1), int(shape.group(2))
        if not path.startswith(COMMANDS_PREFIX):
            findings.append("pair %d: After path `%s` is outside %s" % (n, path, COMMANDS_PREFIX))
            continue
        key = path[len(COMMANDS_PREFIX):]
        if key not in corpus:
            findings.append("pair %d: After path `%s` is not in the plan corpus" % (n, key))
            continue
        scanned = plan_text._scan(corpus[key])
        idx = line - 1
        if idx < 1 or idx >= len(scanned) or scanned[idx][1] != "body" or scanned[idx - 1][1] != "open":
            findings.append("pair %d: line %d of %s does not open the body of a fenced block" % (n, line, key))
            continue
        info = plan_text._FENCE_OPEN.match(scanned[idx - 1][0]).group(2).strip()
        if not info.startswith("choice"):
            findings.append("pair %d: the block at %s:%d has info string `%s`, not `choice`" % (n, key, line, info))
            continue
        live = []
        while idx < len(scanned) and scanned[idx][1] == "body":
            live.append(scanned[idx][0])
            idx += 1
        if _dedent(live) != _dedent(after_lines):
            findings.append("pair %d: After differs from the live choice block at %s:%d" % (n, key, line))
        if "before" in pair and _dedent(pair["before"][1]) == _dedent(after_lines):
            findings.append("pair %d: Before and After are identical" % n)
    return findings


def _git(*args):
    return subprocess.run(
        ["git", "-C", str(REPO_ROOT)] + list(args),
        capture_output=True, text=True, check=False,
    )


def check_before(rules_text):
    """(findings, skip reason) for the Before side of pairs 1 and 2.

    The reason is set, and findings are empty for that pair, when git is not
    available or the cited commit is not in the clone (a shallow clone).
    """
    findings = []
    skipped = []
    parsed = pair_sections(rules_text)
    for n in PAIRS:
        pair = parsed[n]
        if isinstance(pair, str):
            findings.append(pair)
            continue
        findings.extend(pair["findings"])
        if "before" not in pair or pair["before"][0] is None:
            continue
        citation, before_lines = pair["before"]
        shape = _BEFORE_SHAPE.match(citation)
        if not shape:
            findings.append("pair %d: Before citation `%s` is not <commit>:<path>:<line>" % (n, citation))
            continue
        commit, path, line = shape.group(1), shape.group(2), int(shape.group(3))
        try:
            reachable = _git("cat-file", "-e", commit + "^{commit}").returncode == 0
        except FileNotFoundError:
            skipped.append("pair %d: git is not available, cannot read commit %s" % (n, commit))
            continue
        if not reachable:
            skipped.append("pair %d: commit %s is not in this clone (shallow clone?)" % (n, commit))
            continue
        shown = _git("show", "%s:%s" % (commit, path))
        if shown.returncode != 0:
            findings.append("pair %d: git show %s:%s failed" % (n, commit, path))
            continue
        old = shown.stdout.split("\n")[line - 1:line - 1 + len(before_lines)]
        if _dedent(old) != _dedent(before_lines):
            findings.append("pair %d: Before differs from %s:%s from line %d" % (n, commit, path, line))
    return findings, "; ".join(skipped)


def test_pair_after_matches_live_choice_block():
    findings = check_after(plan_text.load_corpus(), _rules_text())
    assert not findings, "\n".join(findings)


def test_pair_before_matches_commit_text():
    findings, reason = check_before(_rules_text())
    assert not findings, "\n".join(findings)
    if reason:
        pytest.skip(reason)


def test_after_check_fails_on_drifted_copy(tmp_path):
    rules = _rules_text()
    live = plan_text.load_corpus()
    assert not check_after(live, rules)
    parsed = pair_sections(rules)
    for n in PAIRS:
        citation = parsed[n]["after"][0]
        path, line = _AFTER_SHAPE.match(citation).groups()
        key = path[len(COMMANDS_PREFIX):]
        # A copy of the live file with one line of the block altered.
        copy_root = tmp_path / ("pair-%d" % n)
        target = copy_root / key
        target.parent.mkdir(parents=True)
        lines = live[key].split("\n")
        lines[int(line)] = lines[int(line)] + " drifted"
        target.write_text("\n".join(lines), encoding="utf-8")
        drifted = plan_text.load_corpus(copy_root)
        findings = check_after(drifted, rules)
        assert any("pair %d: After differs" % n in f for f in findings), findings


def test_after_check_requires_a_choice_block_at_the_cited_line():
    rules = _rules_text()
    live = plan_text.load_corpus()
    parsed = pair_sections(rules)
    citation = parsed[1]["after"][0]
    key = _AFTER_SHAPE.match(citation).group(1)[len(COMMANDS_PREFIX):]
    # An opening fence with no `choice` info string is not a live choice site.
    plain = dict(live)
    plain[key] = live[key].replace("```choice", "```text", 1)
    findings = check_after(plain, rules)
    assert any("not `choice`" in f for f in findings), findings


def test_pair_examples_are_distinct_and_untagged():
    parsed = pair_sections(_rules_text())
    for n in PAIRS:
        assert not isinstance(parsed[n], str), parsed[n]
        assert not parsed[n]["findings"], parsed[n]["findings"]
        assert _dedent(parsed[n]["before"][1]) != _dedent(parsed[n]["after"][1])
