"""Structure-only guard on how the commands ask the user a question.

Two things are pinned, both over the text of the three command routers and the
files under their `references/` directories:

  1. Every fenced block tagged `choice`, `choice consent` or `choice edit`
     holds no internal plugin term (the list lives in `user-communication.md`
     under `#### Internal Terms`) and follows the block grammar of
     `### The choice Block` in the same file.
  2. Every line naming `AskUserQuestion` is either followed by a `choice`
     block or is counted in `scripts/choice-sites-baseline.txt`, so a new,
     untagged place that asks cannot appear unnoticed and a stale count
     cannot linger.

Like `test_prototype_first_options.py`, this reads files as TEXT and asserts
tokens and structure (`choice`, `Options:`, `Term:`, `Source:`,
`(Recommended)`, the table header), never English wording beyond them.

Every check is a pure function over a text or a corpus dict that returns a
list of findings (strings naming the file and the offending term or line), so
the live tests and the fixture self-tests run the same code. The self-tests
never touch the tree.

The commands directory is read through `plan_text.commands_dir()`, which
honours the test-root override, never through `COMMANDS_DIR` directly.
"""

import re
from pathlib import Path

import brainstorm_text
import execute_text
import plan_text

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "scripts" / "choice-sites-baseline.txt"
COMM_REL = Path("references") / "user-communication.md"

CHOICE_INFOS = ("choice", "choice consent", "choice edit")
TERMS_HEADING = r"^Internal Terms$"
TERMS_HEADER_ROW = ("Term", "Why it is internal")
ALLOWED_PREFIX = "Allowed words:"
EXEMPT_LINE_PREFIXES = ("Term:", "Source:")
RECOMMENDED = "(Recommended)"
ESCAPE_HATCH_LABELS = ("other", "none")
MAX_LABEL_WORDS = 5
KINDS = ("runtime", "mention")

_MENTION = re.compile(r"\bAskUserQuestion\b")
_SPAN = re.compile(r"\[[^\]]*\]|<[^>]*>")
_CONDITION_PREFIX = re.compile(r"^\[[^\]]*\]\s*")
_LETTER_PREFIX = re.compile(r"^[A-Z] — ")
_DIGIT_MARK = "<digit>"


# ---------------------------------------------------------------------------
# Corpus
# ---------------------------------------------------------------------------


def load_choice_corpus(commands=None):
    """The three routers and their references as {path relative to commands/: text}."""
    base = Path(commands) if commands is not None else plan_text.commands_dir()
    corpus = {}
    corpus.update(brainstorm_text.load_brainstorm_corpus(base))
    corpus.update(plan_text.load_corpus(base))
    corpus.update(execute_text.load_execute_corpus(base))
    return corpus


def _reader(path):
    """The text module whose fence rules belong to this corpus path."""
    if path == "brainstorm.md" or path.startswith("references/brainstorm/"):
        return brainstorm_text
    if path == "execute.md" or path.startswith("references/execute/"):
        return execute_text
    return plan_text


# ---------------------------------------------------------------------------
# The internal-term list
# ---------------------------------------------------------------------------


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _is_separator(cells):
    return all(re.fullmatch(r":?-{3,}:?", c) for c in cells if c) and any(cells)


def load_internal_terms(comm_text):
    """(terms, allowed_words, findings) parsed from `user-communication.md`.

    The terms are the rows of the one table whose header row is
    `| Term | Why it is internal |` inside `#### Internal Terms`, backticks
    stripped; the allowed words are the comma-separated words of the
    `Allowed words:` line in the same subsection.
    """
    findings = []
    slices = plan_text.heading_slices(comm_text, TERMS_HEADING)
    if not slices:
        return [], [], ["user-communication.md: no `Internal Terms` subsection"]
    lines = slices[0].split("\n")
    terms = []
    header_at = None
    for i, line in enumerate(lines):
        if line.lstrip().startswith("|") and tuple(_cells(line)) == TERMS_HEADER_ROW:
            header_at = i
            break
    if header_at is None:
        findings.append("user-communication.md: no table with header row `| Term | Why it is internal |`")
    else:
        for line in lines[header_at + 1:]:
            if not line.lstrip().startswith("|"):
                break
            cells = _cells(line)
            if _is_separator(cells):
                continue
            term = cells[0].replace("`", "").strip() if cells else ""
            reason = cells[1].strip() if len(cells) > 1 else ""
            if not term:
                findings.append("user-communication.md: an Internal Terms row has an empty term")
                continue
            if not reason:
                findings.append("user-communication.md: Internal Terms row `%s` has an empty reason" % term)
            terms.append(term)
        if not terms and not findings:
            findings.append("user-communication.md: the Internal Terms table has no rows")
    allowed = []
    allowed_line = next((l for l in lines if l.startswith(ALLOWED_PREFIX)), None)
    if allowed_line is None:
        findings.append("user-communication.md: no `Allowed words:` line in `Internal Terms`")
    else:
        allowed = [w.strip().rstrip(".").strip() for w in allowed_line[len(ALLOWED_PREFIX):].split(",")]
        allowed = [w for w in allowed if w]
        if not allowed:
            findings.append("user-communication.md: the `Allowed words:` line lists no words")
    return terms, allowed, findings


def term_pattern(term):
    """Compiled whole-word, case-insensitive matcher for one listed term.

    A hyphen counts as part of a word, so `story-merge` is one word and a bare
    `story` never matches it. `<digit>` in a term stands for one digit, and a
    term ending in it also matches when more characters follow (`Phase 3d`).
    """
    ends_in_digit = term.endswith(_DIGIT_MARK)
    parts = term.split(_DIGIT_MARK)
    body = r"\d".join(
        "".join(r"\s+" if tok.isspace() else re.escape(tok) for tok in re.split(r"(\s+)", part) if tok)
        for part in parts
    )
    tail = "" if ends_in_digit else r"(?![\w-])"
    return re.compile(r"(?<![\w-])" + body + tail, re.IGNORECASE)


def _strip_spans(line):
    return _SPAN.sub("", line)


# ---------------------------------------------------------------------------
# Choice blocks
# ---------------------------------------------------------------------------


def choice_blocks(text, path="plan.md"):
    """[(info, body)] for every fenced block tagged choice, choice consent or choice edit."""
    found = []
    for info, body in _reader(path).fenced_blocks(text):
        norm = " ".join(info.split())
        if norm in CHOICE_INFOS:
            found.append((norm, body))
    return found


def choice_term_findings(path, text, terms):
    """One finding per listed term found in a choice block, naming file, block and term.

    `[...]` and `<...>` spans are placeholders and are stripped first; a line
    starting `Term:` or `Source:` is exempt, which is where an unavoidable
    internal term is glossed.
    """
    patterns = [(t, term_pattern(t)) for t in terms]
    findings = []
    for n, (info, body) in enumerate(choice_blocks(text, path), start=1):
        for line in body.split("\n"):
            if line.strip().startswith(EXEMPT_LINE_PREFIXES):
                continue
            visible = _strip_spans(line)
            for term, pat in patterns:
                if pat.search(visible):
                    findings.append(
                        "%s: `%s` block %d uses the internal term `%s`: %s" % (path, info, n, term, line.strip())
                    )
    return findings


def _parse_option(line):
    """(label, description) of one option line, spans stripped; description None when absent."""
    rest = _strip_spans(line).strip()
    rest = _CONDITION_PREFIX.sub("", rest)
    rest = _LETTER_PREFIX.sub("", rest)
    label, sep, description = rest.partition(" — ")
    return label.strip(), (description.strip() if sep else None)


def choice_grammar_findings(path, text):
    """Findings for the `Options:` line, the `(Recommended)` count and the option shape."""
    findings = []
    for n, (info, body) in enumerate(choice_blocks(text, path), start=1):
        where = "%s: `%s` block %d" % (path, info, n)
        lines = body.split("\n")
        option_marks = [i for i, l in enumerate(lines) if l.strip() == "Options:"]
        if len(option_marks) != 1:
            findings.append("%s has %d `Options:` lines, expected exactly 1" % (where, len(option_marks)))
            continue
        options = [l for l in lines[option_marks[0] + 1:] if l.strip()]
        parsed = [_parse_option(l) for l in options]
        recommended = sum(1 for label, _ in parsed if label.endswith(RECOMMENDED))
        if info == "choice" and recommended != 1:
            findings.append("%s has %d options marked %s, expected exactly 1" % (where, recommended, RECOMMENDED))
        if info == "choice consent" and recommended != 0:
            findings.append("%s has %d options marked %s, expected none" % (where, recommended, RECOMMENDED))
        if info != "choice":
            continue
        for line, (label, description) in zip(options, parsed):
            bare = label[: -len(RECOMMENDED)].strip() if label.endswith(RECOMMENDED) else label
            if bare.casefold() in ESCAPE_HATCH_LABELS:
                continue
            words = len(bare.split())
            if words > MAX_LABEL_WORDS:
                findings.append(
                    "%s option label has %d words, at most %d: %s" % (where, words, MAX_LABEL_WORDS, line.strip())
                )
            if not description:
                findings.append("%s option has no ` — ` description: %s" % (where, line.strip()))
    return findings


# ---------------------------------------------------------------------------
# Tracking every place that asks
# ---------------------------------------------------------------------------


def uncovered_mentions(corpus):
    """{path: [1-based line numbers]} of mention lines no `choice` block covers.

    A mention is a line holding the whole word AskUserQuestion. It is covered
    when a `choice`-tagged fence opens after it and before the next mention or
    the next heading outside a fence. A file with none uncovered is omitted.
    """
    result = {}
    for path, text in corpus.items():
        reader = _reader(path)
        heading_at = {i for i, _, _ in reader.headings(text)}
        pending = None
        uncovered = []
        for i, (line, state) in enumerate(reader._scan(text)):
            if i in heading_at and pending is not None:
                uncovered.append(pending)
                pending = None
            if _MENTION.search(line):
                if pending is not None:
                    uncovered.append(pending)
                pending = i + 1
            if state == "open":
                info = " ".join(re.sub(r"^\s*[`~]+", "", line).split())
                if info in CHOICE_INFOS:
                    pending = None
        if pending is not None:
            uncovered.append(pending)
        if uncovered:
            result[path] = uncovered
    return result


def load_tracking_list(text):
    """([(path, kind, count, reason)], findings) from the tracking list's text."""
    entries = []
    findings = []
    for n, raw in enumerate(text.split("\n"), start=1):
        if not raw.strip() or raw.startswith("#"):
            continue
        fields = raw.split("\t")
        where = "choice-sites-baseline.txt:%d" % n
        if len(fields) != 4:
            findings.append("%s: expected 4 tab-separated fields, found %d" % (where, len(fields)))
            continue
        path, kind, count, reason = (f.strip() for f in fields)
        if kind not in KINDS:
            findings.append("%s: kind `%s` is not one of %s" % (where, kind, ", ".join(KINDS)))
            continue
        if not re.fullmatch(r"[0-9]+", count) or int(count) < 1:
            findings.append("%s: count `%s` is not a positive integer" % (where, count))
            continue
        if not reason.startswith("#") or not reason[1:].strip():
            findings.append("%s: the fourth field must be a non-empty `#` reason" % where)
            continue
        entries.append((path, kind, int(count), reason[1:].strip()))
    return entries, findings


def tracking_findings(corpus, entries):
    """Both directions of the count check, plus a row naming a file outside the corpus."""
    findings = []
    listed = {}
    for path, _kind, count, _reason in entries:
        listed[path] = listed.get(path, 0) + count
    live = uncovered_mentions(corpus)
    for path in sorted(set(listed) | set(live)):
        if path not in corpus:
            findings.append("choice-sites-baseline.txt: `%s` is not a file of the corpus" % path)
            continue
        found = live.get(path, [])
        counted = listed.get(path, 0)
        if len(found) > counted:
            lines = ", ".join(str(n) for n in found[counted:])
            findings.append(
                "%s: %d uncovered AskUserQuestion line(s), the tracking list counts %d (untracked at line %s)"
                % (path, len(found), counted, lines)
            )
        elif counted > len(found):
            findings.append(
                "%s: the tracking list counts %d but only %d line(s) are uncovered; lower the row"
                % (path, counted, len(found))
            )
    return findings


# ---------------------------------------------------------------------------
# Live tests: the tree as it stands
# ---------------------------------------------------------------------------


def _live_comm_text():
    return (plan_text.commands_dir() / COMM_REL).read_text(encoding="utf-8")


def _live_terms():
    terms, _allowed, findings = load_internal_terms(_live_comm_text())
    assert not findings, findings
    return terms


def test_live_internal_term_list_parses():
    terms, allowed, findings = load_internal_terms(_live_comm_text())
    assert not findings, findings
    assert terms
    for word in ("story", "phase", "plan", "branch"):
        assert word in allowed, word


def test_live_choice_blocks_use_no_internal_term():
    terms = _live_terms()
    findings = []
    for path, text in load_choice_corpus().items():
        findings.extend(choice_term_findings(path, text, terms))
    assert not findings, "\n".join(findings)


def test_live_choice_blocks_follow_grammar():
    findings = []
    for path, text in load_choice_corpus().items():
        findings.extend(choice_grammar_findings(path, text))
    assert not findings, "\n".join(findings)


def test_every_mention_is_covered_or_tracked():
    entries, findings = load_tracking_list(BASELINE.read_text(encoding="utf-8"))
    assert not findings, "\n".join(findings)
    findings = tracking_findings(load_choice_corpus(), entries)
    assert not findings, "\n".join(findings)


def test_runtime_pickers_are_never_filed_as_pending():
    entries, _ = load_tracking_list(BASELINE.read_text(encoding="utf-8"))
    runtime_pickers = (
        "references/plan/phase-0-roadmap-mode-detection.md",
        "references/plan/phase-0-design-bundle-detection.md",
        "references/brainstorm/step-0-7-ambiguous-bundle-resolution.md",
        "references/brainstorm/phase-2-visual-variant-rendering.md",
        "references/execute/step-0-9-split-detection.md",
    )
    for path in runtime_pickers:
        kinds = {kind for p, kind, _c, _r in entries if p == path}
        assert "pending" not in kinds, path
        assert "runtime" in kinds or not kinds, path


def test_manual_login_request_is_filed_as_a_mention():
    entries, _ = load_tracking_list(BASELINE.read_text(encoding="utf-8"))
    path = "references/execute/usage-validation-environment.md"
    kinds = {kind for p, kind, _c, _r in entries if p == path}
    assert kinds <= {"mention"}, kinds


def test_tracking_list_opens_with_the_row_rule():
    lines = BASELINE.read_text(encoding="utf-8").split("\n")
    assert lines[0].startswith("#")
    head = " ".join(l.lstrip("#").strip() for l in lines[:8] if l.startswith("#"))
    assert "rows of the files it rewrites" in head
    assert "relative to the row it found" in head


# ---------------------------------------------------------------------------
# Fixture self-tests: the same functions over text written here, never the tree
# ---------------------------------------------------------------------------

FIXTURE_TERMS = ["Pass 2", "story-merge", "Phase <digit>", "OQ", "gate", "bundle"]


def _choice(*lines, info="choice"):
    return "```" + info + "\n" + "\n".join(lines) + "\n```\n"


def _good_choice(question="Which sign-in screen should the plan build on?", option_a="A — Keep it (Recommended) — Smaller review. If wrong, redo it."):
    return _choice(
        "What changes for you: the review gets bigger or smaller.",
        question,
        "Options:",
        option_a,
        "B — Replace it — Matches your wishes but adds files. Revert the commit to undo.",
        "C — Other — Type your own answer.",
    )


def _terms(text, path="plan.md"):
    return choice_term_findings(path, text, FIXTURE_TERMS)


def test_fixture_term_story_merge_fails():
    assert _terms(_choice("Run story-merge now?", "Options:", "A — Yes (Recommended) — Runs it. Undo by reset."))


def test_fixture_term_pass_2_fails():
    assert _terms(_choice("Pass 2 failed for one story.", "Options:", "A — Retry (Recommended) — Runs again. Safe."))


def test_fixture_term_phase_digit_fails():
    assert _terms(_choice("Phase 4 is ready.", "Options:", "A — Go (Recommended) — Starts it. Safe."))


def test_fixture_allowed_words_pass():
    text = _choice(
        "Which branch should the plan use for this story and phase?",
        "Options:",
        "A — Use main (Recommended) — Keeps it simple. Safe.",
    )
    assert _terms(text) == []


def test_fixture_bare_phase_passes_but_phase_with_digit_fails():
    assert _terms(_choice("Start the next phase?", "Options:", "A — Yes (Recommended) — Starts. Safe.")) == []
    assert _terms(_choice("Start Phase 2?", "Options:", "A — Yes (Recommended) — Starts. Safe."))


def test_fixture_hyphen_is_part_of_the_word():
    assert _terms(_choice("Merge this story?", "Options:", "A — Yes (Recommended) — Merges. Safe.")) == []
    assert _terms(_choice("Run STORY-MERGE?", "Options:", "A — Yes (Recommended) — Merges. Safe."))


def test_fixture_term_matching_is_whole_word():
    assert _terms(_choice("Pick the gateway.", "Options:", "A — Yes (Recommended) — Safe. Undo.")) == []
    assert _terms(_choice("Pass the gate.", "Options:", "A — Yes (Recommended) — Safe. Undo."))


def test_fixture_term_on_term_and_source_lines_passes():
    text = _choice(
        "Which sign-in screen should the plan build on?",
        "Term: gate — a plugin checkpoint.",
        "Source: OQ from the research",
        "Options:",
        "A — Keep it (Recommended) — Smaller review. Undo by redoing.",
    )
    assert _terms(text) == []


def test_fixture_term_inside_placeholder_span_is_stripped():
    text = _choice("Pick one for [the gate] and <bundle>.", "Options:", "A — Yes (Recommended) — Safe. Undo.")
    assert _terms(text) == []


def test_fixture_terms_outside_choice_blocks_are_not_checked():
    assert _terms("story-merge runs here.\n\n```bash\nstory-merge\n```\n") == []


def test_fixture_untagged_and_other_fences_are_ignored():
    assert choice_blocks("```text\nOptions:\n```\n") == []
    assert len(choice_blocks(_good_choice() + _choice("x", "Options:", "A — Skip.", info="choice consent"))) == 2


def test_fixture_block_without_options_line_fails():
    assert choice_grammar_findings("plan.md", _choice("What changes for you: x.", "Which one?", info="choice"))


def test_fixture_block_with_two_options_lines_fails():
    text = _choice("Q?", "Options:", "A — Yes (Recommended) — Safe.", "Options:", "B — No — Safe.")
    assert choice_grammar_findings("plan.md", text)


def test_fixture_good_choice_block_passes():
    assert choice_grammar_findings("plan.md", _good_choice()) == []


def test_fixture_choice_with_two_recommended_fails():
    text = _choice(
        "Q?",
        "Options:",
        "A — Keep (Recommended) — Smaller. Undo by redo.",
        "B — Replace (Recommended) — Bigger. Undo by revert.",
    )
    assert choice_grammar_findings("plan.md", text)


def test_fixture_choice_with_no_recommended_fails():
    text = _choice("Q?", "Options:", "A — Keep — Smaller. Undo by redo.", "B — Replace — Bigger. Undo.")
    assert choice_grammar_findings("plan.md", text)


def test_fixture_consent_block_has_none_recommended():
    ok = _choice("Q?", "Options:", "A — Push now — Pushes. Cannot undo.", "B — Not now — Nothing changes.", info="choice consent")
    bad = _choice("Q?", "Options:", "A — Push now (Recommended) — Pushes.", "B — Not now — Nothing.", info="choice consent")
    assert choice_grammar_findings("plan.md", ok) == []
    assert choice_grammar_findings("plan.md", bad)


def test_fixture_option_without_description_fails():
    text = _choice("Q?", "Options:", "A — Keep (Recommended) — Smaller. Undo.", "B — Replace")
    assert choice_grammar_findings("plan.md", text)


def test_fixture_option_with_empty_description_fails():
    text = _choice("Q?", "Options:", "A — Keep (Recommended) — Smaller. Undo.", "B — Replace — ")
    assert choice_grammar_findings("plan.md", text)


def test_fixture_label_over_five_words_fails():
    text = _choice("Q?", "Options:", "A — Keep the current screen as is today (Recommended) — Smaller. Undo.")
    assert choice_grammar_findings("plan.md", text)


def test_fixture_label_of_five_words_passes_and_recommended_suffix_is_not_counted():
    text = _choice("Q?", "Options:", "A — Keep the current screen now (Recommended) — Smaller. Undo.")
    assert choice_grammar_findings("plan.md", text) == []


def test_fixture_other_escape_hatch_passes_without_description():
    text = _choice("Q?", "Options:", "A — Keep (Recommended) — Smaller. Undo.", "Other")
    assert choice_grammar_findings("plan.md", text) == []
    text = _choice("Q?", "Options:", "A — Keep (Recommended) — Smaller. Undo.", "None")
    assert choice_grammar_findings("plan.md", text) == []


def test_fixture_condition_prefix_and_placeholders_are_stripped_from_option_lines():
    text = _choice(
        "Q?",
        "Options:",
        "[when a roadmap exists] A — Use [name] (Recommended) — Smaller review. Undo by redo.",
        "B — Replace it — Bigger. Undo by revert.",
    )
    assert choice_grammar_findings("plan.md", text) == []


def test_fixture_edit_block_is_exempt_from_option_shape_and_recommendation():
    text = _choice("Q?", "Options:", "Adjust", "None - show again", info="choice edit")
    assert choice_grammar_findings("plan.md", text) == []


MENTION = "Present via AskUserQuestion with two options.\n"


def test_fixture_uncovered_mention_fails_the_tracking_check():
    corpus = {"plan.md": "# Title\n\n" + MENTION}
    assert uncovered_mentions(corpus) == {"plan.md": [3]}
    assert tracking_findings(corpus, [])


def test_fixture_mention_followed_by_choice_block_passes_the_tracking_check():
    corpus = {"plan.md": "# Title\n\n" + MENTION + "\n" + _good_choice()}
    assert uncovered_mentions(corpus) == {}
    assert tracking_findings(corpus, []) == []


def test_fixture_choice_after_the_next_heading_does_not_cover_a_mention():
    corpus = {"plan.md": "# A\n\n" + MENTION + "\n# B\n\n" + _good_choice()}
    assert uncovered_mentions(corpus) == {"plan.md": [3]}


def test_fixture_choice_after_the_next_mention_covers_only_the_last():
    corpus = {"plan.md": "# A\n\n" + MENTION + "\n" + MENTION + "\n" + _good_choice()}
    assert uncovered_mentions(corpus) == {"plan.md": [3]}


def test_fixture_a_non_choice_fence_does_not_cover():
    corpus = {"plan.md": "# A\n\n" + MENTION + "\n```text\nx\n```\n"}
    assert uncovered_mentions(corpus) == {"plan.md": [3]}


def test_fixture_a_hash_inside_a_fence_is_not_a_heading():
    corpus = {"plan.md": "# A\n\n" + MENTION + "\n```bash\n# comment\n```\n\n" + _good_choice()}
    assert uncovered_mentions(corpus) == {}


def test_fixture_mentions_are_counted_per_line_not_per_occurrence():
    corpus = {"plan.md": "# A\n\nAskUserQuestion and AskUserQuestion again.\n"}
    assert uncovered_mentions(corpus) == {"plan.md": [3]}


def test_fixture_whole_word_only():
    assert uncovered_mentions({"plan.md": "# A\n\nAskUserQuestionTool and MyAskUserQuestion.\n"}) == {}


def test_fixture_baseline_count_matching_live_passes():
    corpus = {"plan.md": "# A\n\n" + MENTION}
    entries = [("plan.md", "mention", 1, "skip statement")]
    assert tracking_findings(corpus, entries) == []


def test_fixture_baseline_count_above_live_fails():
    corpus = {"plan.md": "# A\n\n" + MENTION}
    findings = tracking_findings(corpus, [("plan.md", "mention", 2, "skip statement")])
    assert findings and "plan.md" in findings[0]


def test_fixture_baseline_row_split_by_kind_is_summed():
    corpus = {"plan.md": "# A\n\n" + MENTION + "\nAskUserQuestion again.\n"}
    entries = [("plan.md", "mention", 1, "a"), ("plan.md", "runtime", 1, "b")]
    assert tracking_findings(corpus, entries) == []


def test_fixture_baseline_naming_a_file_outside_the_corpus_fails():
    findings = tracking_findings({"plan.md": "# A\n"}, [("ghost.md", "mention", 1, "gone")])
    assert findings and "ghost.md" in findings[0]


def test_fixture_each_reader_resolves_its_own_files():
    corpus = {
        "brainstorm.md": "# A\n\n" + MENTION,
        "references/execute/step.md": "# A\n\n" + MENTION,
        "references/plan/phase.md": "# A\n\n" + MENTION,
    }
    assert sorted(uncovered_mentions(corpus)) == sorted(corpus)


def _tracking(*lines):
    return load_tracking_list("\n".join(lines))


def test_fixture_tracking_list_accepts_a_well_formed_row_and_skips_comments_and_blanks():
    entries, findings = _tracking("# header", "", "plan.md\tmention\t2\t# a skip statement")
    assert findings == []
    assert entries == [("plan.md", "mention", 2, "a skip statement")]


def test_fixture_tracking_list_rejects_an_unknown_kind():
    assert _tracking("plan.md\tmaybe\t1\t# why")[1]


def test_pending_kind_is_refused():
    """A fixed-text question is rewritten into a `choice` block, never parked in the list."""
    assert "pending" not in KINDS
    entries, findings = _tracking("plan.md\tpending\t1\t# a rewrite that has not happened yet")
    assert entries == []
    assert findings and "pending" in findings[0]
    live, live_findings = load_tracking_list(BASELINE.read_text(encoding="utf-8"))
    assert not live_findings, live_findings
    assert all(kind in KINDS for _path, kind, _count, _reason in live)


def test_fixture_tracking_list_rejects_non_positive_counts():
    assert _tracking("plan.md\tmention\t0\t# why")[1]
    assert _tracking("plan.md\tmention\t-1\t# why")[1]
    assert _tracking("plan.md\tmention\tmany\t# why")[1]


def test_fixture_tracking_list_rejects_an_empty_reason():
    assert _tracking("plan.md\tmention\t1\t#")[1]
    assert _tracking("plan.md\tmention\t1\t#   ")[1]
    assert _tracking("plan.md\tmention\t1\twhy without hash")[1]
    assert _tracking("plan.md\tmention\t1")[1]


FIXTURE_COMM = """# Title

#### Internal Terms

Intro line.

| Term | Why it is internal |
| --- | --- |
| `Pass 2` | A stage of the pipeline. |
| `story-merge` | A step the plan runs. |

Allowed words: story, phase, plan, branch.

### Next
"""


def test_fixture_internal_terms_parse():
    terms, allowed, findings = load_internal_terms(FIXTURE_COMM)
    assert findings == []
    assert terms == ["Pass 2", "story-merge"]
    for word in ("story", "phase", "plan", "branch"):
        assert word in allowed


def test_fixture_internal_terms_missing_subsection_fails():
    assert load_internal_terms("# Title\n\nAllowed words: story.\n")[2]


def test_fixture_internal_terms_missing_table_fails():
    assert load_internal_terms("#### Internal Terms\n\nAllowed words: story.\n")[2]


def test_fixture_internal_terms_other_table_header_is_not_the_table():
    text = FIXTURE_COMM.replace("| Term | Why it is internal |", "| Name | Meaning |")
    assert load_internal_terms(text)[2]


def test_fixture_internal_terms_missing_allowed_line_fails():
    assert load_internal_terms(FIXTURE_COMM.replace("Allowed words: story, phase, plan, branch.\n", ""))[2]


def test_fixture_internal_terms_empty_reason_fails():
    text = FIXTURE_COMM.replace("| A step the plan runs. |", "|  |")
    findings = load_internal_terms(text)[2]
    assert findings and "story-merge" in findings[0]


def test_fixture_term_pattern_phase_digit():
    pat = term_pattern("Phase <digit>")
    assert pat.search("Start Phase 4 now")
    assert pat.search("phase   4")
    assert pat.search("Phase 3d.5")
    assert not pat.search("Start the next phase")
    assert not pat.search("Phase four")


def test_fixture_commands_dir_goes_through_plan_text(monkeypatch, tmp_path):
    (tmp_path / "plan.md").write_text("# A\n\n" + MENTION, encoding="utf-8")
    monkeypatch.setenv(plan_text.ROOT_ENV, str(tmp_path))
    assert plan_text.commands_dir() == tmp_path
    assert sorted(load_choice_corpus()) == ["plan.md"]
