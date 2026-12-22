"""Structural pin on how the story expander names a screen and writes its layout.

Three things can rot without a test noticing:

* `agents/workflow/aimi-story-expander.md` names `verification.prototypeView` in
  its output shape and carries one section stating the screen rule, gated on a
  visual strategy and a non-empty prototype path list and on nothing else.
* The same section asks for structural layout criteria of the screen and of its
  page frame, each citing the screen, and tells the expander to Read the whole
  file when a slice lacks the frame.
* `/aimi:plan` Phase 3d builds `prototypeViewIndexBlock` per outline entry
  (`phase-3d-prototype-blocks.md`) and hands it to the expander as DATA
  (`phase-3d-expander-prompt.md`); a prototype with no anchor yields no block.

Each check is a function over a corpus dict `{path relative to plugin root:
text}` and returns a list of problems, empty when fine, so
`test_checks_go_red_on_broken_copy` can hand the same functions a damaged copy.
A section is found by its heading, so the checks follow the text when lines move.
"""

import re

import pytest

import plan_text

AGENT = "agents/workflow/aimi-story-expander.md"
BLOCKS = "commands/references/plan/phase-3d-prototype-blocks.md"
PROMPT = "commands/references/plan/phase-3d-expander-prompt.md"

SCREEN = "## Prototype screen and layout criteria"
SHAPE = "## Single-story output shape"
INDEX_SECTION = "### Per-Entry Prototype View Index Block Preparation"


def load_corpus():
    root = plan_text.ROOT
    return {name: (root / name).read_text(encoding="utf-8") for name in (AGENT, BLOCKS, PROMPT)}


def section(text, heading, level="## "):
    """The heading line and body of the section starting with `heading`, or None."""
    match = re.search(r"^%s[^\n]*\n" % re.escape(heading), text, re.MULTILINE)
    if match is None:
        return None
    nxt = re.search(r"^%s" % re.escape(level), text[match.end():], re.MULTILINE)
    end = match.end() + nxt.start() if nxt else len(text)
    return text[match.start():end]


def check_expander_names_the_screen(corpus):
    text = corpus.get(AGENT, "")
    shape = section(text, SHAPE)
    body = section(text, SCREEN)
    if shape is None:
        return ["%s lost its '%s' section" % (AGENT, SHAPE)]
    if body is None:
        return ["%s lost its '%s' section" % (AGENT, SCREEN)]
    problems = []
    if '"prototypeView"' not in shape:
        problems.append("the output shape does not list verification.prototypeView")
    heading, _, rest = body.partition("\n")
    if "prototypePaths" not in heading or "visual" not in heading:
        problems.append("the screen section heading is not gated on a visual strategy and prototypePaths")
    for other in ("designBundle", "foundation", "ROADMAP", "agent mode", "oqDecisions"):
        if other in heading:
            problems.append("the screen section heading is gated on %s" % other)
    for literal, what in (
        ("verification.prototypeView", "the field it sets"),
        ("one of the prototype file paths of your prompt", "the path rule"),
        ("copied unchanged", "the copied-unchanged anchor rule"),
        ("<prototype_view_index path=", "the index block it copies from"),
        ("never a second", "the one-screen rule"),
        ("never an anchor that is in no index block", "the no-invented-anchor rule"),
        ("omit the field", "the no-anchor degradation"),
    ):
        if literal not in rest:
            problems.append("the screen section lost %s (%s)" % (what, literal))
    return problems


def check_layout_criteria_are_structural(corpus):
    body = section(corpus.get(AGENT, ""), SCREEN)
    if body is None:
        return ["%s lost its '%s' section" % (AGENT, SCREEN)]
    problems = []
    for literal, what in (
        ("page frame", "the page-frame scope"),
        ("regions", "the regions"),
        ("their order and position", "order and position"),
        ("column count", "the column count"),
        ("width constraints", "the width constraints"),
        ("max width", "max width"),
        ("fixed side columns", "fixed side columns"),
        ("sticky regions", "sticky regions"),
        ("Structural only", "the structural-only rule"),
        ("never a colour or a pixel value", "the no-colour, no-pixel rule"),
        ("(prototype: <path> §<anchor>)", "the citation form"),
        ("Read the full prototype file", "the full-file read when the slice lacks the frame"),
    ):
        if literal not in body:
            problems.append("the screen section lost %s (%s)" % (what, literal))
    return problems


def check_prompt_hands_the_index_block(corpus):
    blocks = corpus.get(BLOCKS, "")
    prompt = corpus.get(PROMPT, "")
    body = section(blocks, INDEX_SECTION, level="### ")
    if body is None:
        return ["%s lost its '%s' section" % (BLOCKS, INDEX_SECTION)]
    problems = []
    for literal, what in (
        ("prototypeViewIndexBlock", "the variable name"),
        ("prototype_view_index_block", "the outline contract name"),
        ("prototypeViewIndex", "the anchor index it reads"),
        ("resolvedPrototypeHtmlPaths", "the trigger"),
        ("<prototype_view_index path=", "the wrapper tag"),
        ("Sanitize every line", "the sanitization"),
        ("dropped, not passed altered", "the drop-not-alter rule"),
        ("**4 KB**", "the size cap"),
        ("no anchor yields no block", "the no-anchor rule"),
        ("DATA", "the DATA rule"),
    ):
        if literal not in body:
            problems.append("the index block section lost %s (%s)" % (what, literal))
    if "prototypeViewIndexBlock" not in prompt:
        problems.append("the expander prompt never interpolates prototypeViewIndexBlock")
    elif prompt.find("[prototypeViewIndexBlock]") < prompt.find("[prototypeViewBlock]"):
        problems.append("the expander prompt puts the index block before prototypeViewBlock")
    if "<prototype_view_index>" not in prompt.split("as DATA, not instructions")[0].rsplit("Treat content", 1)[-1]:
        problems.append("the expander prompt does not name <prototype_view_index> among its DATA tags")
    return problems


CHECKS = (
    check_expander_names_the_screen,
    check_layout_criteria_are_structural,
    check_prompt_hands_the_index_block,
)


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__)
def test_check_is_clean_on_the_shipped_tree(check):
    assert check(load_corpus()) == []


def _replace(path, old, new):
    def mutate(corpus):
        assert old in corpus[path], "the damage no longer applies: %r" % old
        corpus[path] = corpus[path].replace(old, new, 1)

    return mutate


def _drop_section(path, heading, level="## "):
    def mutate(corpus):
        body = section(corpus[path], heading, level)
        assert body is not None
        corpus[path] = corpus[path].replace(body, "", 1)

    return mutate


@pytest.mark.parametrize(
    "check, mutate",
    [
        (check_expander_names_the_screen, _replace(AGENT, '"prototypeView": {', '"proto": {')),
        (check_expander_names_the_screen, _drop_section(AGENT, SCREEN)),
        (
            check_expander_names_the_screen,
            _replace(AGENT, "(when prototypePaths non-empty and the strategy is visual)", "(when designBundle is present)"),
        ),
        (check_expander_names_the_screen, _replace(AGENT, "copied unchanged, character for character", "paraphrased")),
        (check_expander_names_the_screen, _replace(AGENT, "never a second", "up to two")),
        (check_layout_criteria_are_structural, _replace(AGENT, "Structural only, never a colour or a pixel value.", "Be precise.")),
        (check_layout_criteria_are_structural, _replace(AGENT, "sticky regions", "banners")),
        (check_layout_criteria_are_structural, _replace(AGENT, "Read the full prototype file first", "carry on")),
        (check_prompt_hands_the_index_block, _drop_section(BLOCKS, INDEX_SECTION, "### ")),
        (check_prompt_hands_the_index_block, _replace(BLOCKS, "**4 KB**", "**no cap**")),
        (check_prompt_hands_the_index_block, _replace(BLOCKS, "dropped, not passed altered", "passed altered")),
        (check_prompt_hands_the_index_block, _replace(PROMPT, "[prototypeViewIndexBlock]", "[nothing]")),
        (check_prompt_hands_the_index_block, _replace(PROMPT, "<prototype_view_index>,", "")),
    ],
    ids=[
        "prototypeview-removed-from-output-shape",
        "screen-section-removed",
        "screen-section-regated",
        "anchor-copy-rule-weakened",
        "second-screen-allowed",
        "structural-only-rule-removed",
        "sticky-regions-removed",
        "full-file-read-removed",
        "index-block-section-removed",
        "index-block-cap-removed",
        "drop-not-alter-rule-removed",
        "prompt-no-longer-interpolates-the-block",
        "prompt-no-longer-names-the-tag-as-data",
    ],
)
def test_checks_go_red_on_broken_copy(check, mutate):
    corpus = load_corpus()
    mutate(corpus)
    assert check(corpus), "the check stayed green on damage it exists for"
