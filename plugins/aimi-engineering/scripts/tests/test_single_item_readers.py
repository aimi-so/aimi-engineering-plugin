"""Pins the single-item readers rule and the path its section takes.

When a change makes something that was single become several, code written for
one keeps reading the one, and nothing fails until the second instance exists.
The codebase researcher lists that code in a `## Single-Item Readers` section
(`commands/references/single-item-readers.md`) when its prompt carries the
rules path. `/aimi:plan` copies the section into the consolidation (Phase 1.6),
names the outline entry that changes each reader (Phase 3b.5, shown at the
Phase 3c gate and handed to that entry's expander), and the cross-story auditor
reports a reader no story names (concern 10). Each assertion here is one link.
"""

import json
import os
import re
import shutil
import subprocess
import sys

import pytest

PLUGIN = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HEADING = "## Single-Item Readers"
PROMPT_LINE = "[If SINGLE_ITEM_RULES was echoed]: SINGLE_ITEM_RULES: [SINGLE_ITEM_RULES]"
RESOLVE_LINE = (
    'R="$(cd "$(dirname "$AIMI_CLI")/.." && pwd)/commands/references/single-item-readers.md"; '
    '[ -f "$R" ] && echo "SINGLE_ITEM_RULES=$R" || echo "SINGLE_ITEM_RULES_MISSING=$R"'
)
SHELLS = [s for s in ("bash", "zsh") if shutil.which(s)]


def _read(*parts):
    with open(os.path.join(PLUGIN, *parts), encoding="utf-8") as handle:
        return handle.read()


def _section(text, start, end):
    begin = text.index(start)
    return text[begin : text.index(end, begin + len(start))]


RULES = _read("commands", "references", "single-item-readers.md")
RESEARCHER = _read("agents", "research", "aimi-codebase-researcher.md")
PLAN_RESEARCH = _read("commands", "references", "plan", "phase-1-local-research.md")
BRAINSTORM_RESEARCH = _read("commands", "references", "brainstorm", "phase-1-research.md")
PLANNER_SKILL = _read("skills", "task-planner", "SKILL.md")
PLANNER_PHASES = _read("skills", "task-planner", "references", "pipeline-phases.md")
CONSOLIDATION = _read("commands", "references", "plan", "phase-1-6-research-consolidation.md")
OWNERSHIP = _read("commands", "references", "plan", "phase-3b5-ownership.md")
ROUTER = _read("commands", "plan.md")
OUTLINE_GATE = _read("commands", "references", "plan", "phase-3c-outline-gate.md")
EXPANDER_PROMPT = _read("commands", "references", "plan", "phase-3d-expander-prompt.md")
EXPANDER = _read("agents", "workflow", "aimi-story-expander.md")
AUDITOR = _read("agents", "review", "aimi-cross-story-auditor.md")
AUDIT_SPAWN = _read("commands", "references", "plan", "phase-3d5-audit-spawn.md")
ANALYZER = _read("agents", "workflow", "aimi-spec-flow-analyzer.md")


# --- the rule and its section contract --------------------------------------


def test_the_rules_name_the_signals_and_the_data_flow_step():
    for signal in ("`LIMIT 1`", "`findFirst`", "`first()`", "`[0]`", "`PRIMARY`", "unique index"):
        assert signal in RULES, signal
    assert "From each write of the structure that will multiply, list every read" in RULES


def test_the_section_heading_and_line_are_a_locked_contract():
    assert f"The section opens with the locked token `{HEADING}` at column 0" in RULES
    assert "sits before `## Open Questions`" in RULES
    line = "- <path>:<line> | project: <key or .> | reads: <what it reads as the one> | class: <all|primary-only|undecided> | why: <the evidence>"
    assert line in RULES
    assert "never by splitting on every `|`" in RULES
    # 3b.5 matches an undecided reader to its research question by this path,
    # so both must be relative to the same root.
    assert "the same root a `cited:` path of `## Open Questions` is relative to" in RULES
    assert "`project:` is that folder's name with no trailing slash" in RULES
    assert "§ Artifact Language Rule" in RULES


def test_none_and_a_missing_section_are_two_answers():
    assert "The bare line `None` means the check ran and found no reader" in RULES
    assert "No section means the check did not run" in RULES
    assert "`None` is never written for a check that did not run." in RULES


def test_an_undecided_reader_is_also_a_research_question_no_name_search_settles():
    # Phase 1.8a settles a doubt only by finding its `name:` in the cited file;
    # an entry with no `name:` is not-checkable and goes on to be asked.
    assert "Every `undecided` reader is asked in exactly one entry of `## Open Questions`" in RULES
    assert "has no `name:` field, so no name search can settle it" in RULES


def test_readers_of_one_decision_share_one_question():
    rule = _section(RULES, "## Undecided Readers as Questions", "## Section")
    assert "Readers that depend on the same decision share one entry." in rule
    assert "\n  - also: <path>:<line>\n" in rule
    assert "never at column 0" in rule
    assert "Share an entry only when one answer settles every reader in it." in rule
    assert "or you are not sure, write two entries" in rule
    # Phase 1.8 shows the doubt text and not its nested lines, so the reach of
    # the answer has to be in the text.
    assert "says how many places the answer covers" in rule


def _example():
    body = RULES[RULES.index("```markdown\n") + len("```markdown\n") :]
    return body[: body.index("\n```")] + "\n"


def test_the_example_asks_every_undecided_reader_once(tmp_path):
    # The example goes through the real doubt check: a nested line must not
    # become an entry of its own, and the entry must be left for the user.
    example = _example()
    undecided = re.findall(r"^- (\S+:\d+) \| .* \| class: undecided \|", example, re.MULTILINE)
    asked = re.findall(r" \| cited: (\S+:\d+)", example) + re.findall(r"^  - also: (\S+:\d+)$", example, re.MULTILINE)
    assert len(undecided) == 2
    assert sorted(asked) == sorted(undecided)
    research = tmp_path / "x-codebase.md"
    research.write_text(example, encoding="utf-8")
    out = subprocess.run(
        [sys.executable, os.path.join(PLUGIN, "scripts", "research_oq.py"), "--file", str(research), "--project-root", str(tmp_path)],
        capture_output=True, text=True, check=True,
    )
    entries = json.loads(out.stdout)["entries"]
    assert [(e["anchor"], e["status"]) for e in entries] == [("x-codebase.md:OQ1", "not-checkable")]


def test_a_partial_list_says_so_and_never_beside_none():
    assert "A last line `Partial: <what was not opened>`, at column 0 and with no `- `" in RULES
    assert "stands alone when no reader was found" in RULES
    assert "`None` is never written beside it" in RULES
    readers = _section(_example(), HEADING, "## Open Questions").strip().splitlines()
    assert readers[-1].startswith("Partial: ")


def test_the_reader_fields_are_sanitized_and_capped():
    assert "A reader sanitizes `reads:`, `why:` and the `Partial:` text before showing or passing them" in RULES
    assert "cut to 200 characters each" in RULES


# --- the researcher writes it when its prompt carries the rules path ---------


def test_the_researcher_writes_the_section_only_with_the_rules_path():
    assert "When your prompt carries `SINGLE_ITEM_RULES`, an absolute path, read that" in RESEARCHER
    assert "`## Single-Item Readers` section it describes before" in RESEARCHER
    assert "With no such path, or a file you cannot read, write no such" in RESEARCHER
    assert "`None` would claim a" in RESEARCHER


@pytest.mark.parametrize(
    "name, text",
    [("plan", PLAN_RESEARCH), ("brainstorm", BRAINSTORM_RESEARCH), ("task-planner", PLANNER_SKILL)],
)
def test_each_spawn_site_resolves_the_path_and_passes_it(name, text):
    assert RESOLVE_LINE in text, name
    assert "SINGLE_ITEM_RULES_MISSING" in text, name
    # The prompt line sits inside the codebase researcher's Task block and
    # nowhere else, so no other researcher is handed the rules.
    start = text.index('Task subagent_type="aimi-engineering:research:aimi-codebase-researcher"')
    spawn = text[start : text.index("\n```", start)]
    spawn = spawn.split("\nTask subagent_type=")[0]
    assert PROMPT_LINE in spawn, name
    assert text.count(PROMPT_LINE) == 1, name


def test_the_task_planner_reference_carries_the_same_prompt_line():
    agent1 = _section(PLANNER_PHASES, "### Agent 1: aimi-codebase-researcher", "### Agent 2:")
    assert PROMPT_LINE in agent1


def _block_after(text, heading):
    body = text[text.index(heading) :]
    start = body.index("```bash\n") + len("```bash\n")
    return body[start : body.index("```", start)]


@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("present", [True, False])
def test_the_resolution_block_finds_the_file_beside_the_cli(tmp_path, shell, present):
    block = _block_after(PLAN_RESEARCH, "### Resolve the Single-Item Rules")
    plugin = tmp_path / "plugin"
    (plugin / "scripts").mkdir(parents=True)
    cli = plugin / "scripts" / "aimi-cli.sh"
    cli.write_text("#!/bin/sh\n", encoding="utf-8")
    rules = plugin / "commands" / "references" / "single-item-readers.md"
    if present:
        rules.parent.mkdir(parents=True)
        rules.write_text("# rules\n", encoding="utf-8")
    config = tmp_path / "config"
    config.mkdir()
    (config / "cli-path").write_text(str(cli), encoding="utf-8")
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "AIMI_CONFIG_DIR": str(config)}
    result = subprocess.run([shell, "-c", block], env=env, capture_output=True, text=True, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    real = os.path.realpath(rules.parent) if present else None
    line = result.stdout.strip().splitlines()[-1]
    if present:
        assert line == f"SINGLE_ITEM_RULES={os.path.join(real, 'single-item-readers.md')}"
    else:
        assert line.startswith("SINGLE_ITEM_RULES_MISSING=")


def test_the_three_blocks_are_the_same_text():
    plan = _block_after(PLAN_RESEARCH, "### Resolve the Single-Item Rules")
    brainstorm = _block_after(BRAINSTORM_RESEARCH, "#### Resolve the Single-Item Rules")
    planner = _block_after(PLANNER_SKILL, "**Single-item rules:**")
    assert plan == brainstorm == planner


# --- Phase 1.6 copies it, from the file ---------------------------------------


def test_the_consolidation_has_a_sixth_section_copied_from_the_file():
    assert "6. **Single-Item Readers**" in CONSOLIDATION
    assert "never summarized" in CONSOLIDATION
    assert "with ` | source: <basename>` appended" in CONSOLIDATION
    assert "**Section 6 is read from the file, not the summary.**" in CONSOLIDATION
    assert "`None (checked: <basename>)`" in CONSOLIDATION
    assert "`Not checked: <basename>`" in CONSOLIDATION
    assert "A `Partial:` line is copied and sanitized the same way" in CONSOLIDATION


def test_the_task_planner_consolidation_and_stories_carry_the_readers():
    assert "6. **Single-Item Readers**" in PLANNER_PHASES
    assert "**Give every single-item reader a story.**" in PLANNER_PHASES
    assert "and its `Partial:` line when it has one" in PLANNER_PHASES


# --- Phase 3b.5 names the entry that changes each reader ----------------------


def test_the_ownership_step_takes_all_and_undecided_readers():
    assert "**Which readers.**" in OWNERSHIP
    assert "of class `all` or `undecided`" in OWNERSHIP
    # The research file is never edited, so an answered undecided reader still
    # reads `undecided`; its answer comes from its research question.
    assert "an `undecided` reader keeps that class after it is answered" in OWNERSHIP
    # A grouped question names the other readers on nested lines only.
    assert "in its `cited:` field or on a nested `also:` line" in OWNERSHIP
    assert "or only a `[deferred: ...]` one, the reader is owned like an `all` reader" in OWNERSHIP


def test_every_reader_gets_an_owner_none_or_not_needed():
    assert "reader <path>:<line>: <reads, at most 120 characters> → <idx of the owning entry>" in OWNERSHIP
    assert "When the recorded answer leaves it reading the same one it reads today, write `→ not needed (<label>)`" in OWNERSHIP
    # "Only the one its own parent has" is neither every instance nor today's
    # one: reading it as "not needed" would leave the code on the first one.
    assert "An answer that makes it read a chosen one" in OWNERSHIP
    assert "still changes the code, so it needs an owner" in OWNERSHIP
    assert "When no entry edits it, write `→ none`." in OWNERSHIP
    assert "`single-item readers: not checked (<basename>)`" in OWNERSHIP


def test_a_reader_path_is_compared_as_the_story_spells_it():
    # The reader's path starts with its repository folder in a layout of
    # several repositories; `implementation.files` never does. Without the
    # strip, every reader there would read as owned by no story.
    rule = "drop that leading folder and its `/`"
    assert rule in OWNERSHIP
    assert rule in _concern_ten()


def test_the_gate_joins_readers_by_owner_and_never_an_unowned_one():
    show = _section(OWNERSHIP, "**Show the readers by owner.**", "**Rebuild after every outline edit.**")
    assert "`ownershipLines` keeps one line per reader" in show
    assert "readers with the same owner share one line, and so do readers with the same `not needed` label" in show
    assert "A joined line names every reader" in show
    assert "A reader ending in `→ none` is never joined" in show
    assert "Every line ending in `→ none` comes first." in show
    assert "Readers with the same owner are joined on one line, as Phase 3b.5 says." in OUTLINE_GATE


def test_two_entries_editing_the_file_have_a_tie_break():
    assert "when two entries edit it, the one whose title or summary names what the reader reads" in OWNERSHIP


def test_a_not_needed_answer_at_the_gate_is_recorded_and_survives_the_rebuild():
    # The lines are built again before every render: an answer kept nowhere
    # would bring the same line back as `none`.
    assert '"anchor": "outline:edit:not-needed"' in OUTLINE_GATE
    rebuild = _section(OWNERSHIP, "**Rebuild after every outline edit.**", "**Hand each story its stages.**")
    assert "`outline:edit:not-needed`" in rebuild
    assert "`→ not needed (answered at the gate)`" in rebuild


def test_a_partial_list_reaches_the_gate_and_the_agent_log():
    assert "`single-item readers: partial (<basename>): <its text>`" in OWNERSHIP
    nothing = OWNERSHIP[OWNERSHIP.index("**Nothing to own:**") :].split("\n")[0]
    assert "no `Not checked:` or `Partial:` line" in nothing
    assert "a `partial` line names the files it left unopened" in OUTLINE_GATE
    assert "A `not checked` or `partial` line is emitted as it is, after `[warn] `" in OWNERSHIP
    assert "its `[warn] single-item readers:` lines" in OUTLINE_GATE


def test_agent_mode_warns_for_each_unowned_reader():
    assert "[warn] single-item reader <path>:<line> has no outline entry" in OWNERSHIP
    assert "`[warn] single-item reader` lines of Phase 3b.5" in OUTLINE_GATE


def test_the_router_runs_the_step_for_readers_too():
    entry = _section(ROUTER, "## Phase 3b.5: Ownership Check", "## Phase 3c: Outline Gate")
    assert "Single-Item Readers) lists a reader of class `all` or `undecided` or a `Not checked:` or `Partial:` line" in entry


def test_the_gate_shows_readers_beside_the_stages():
    assert "the code that reads only one item, with the story that builds or changes each" in OUTLINE_GATE
    assert "A `not checked` line says the research behind it never looked for such readers" in OUTLINE_GATE


def test_the_owning_expander_gets_its_readers_as_data():
    assert "one line per reader, `reader <path>:<line> (project <key>): <reads>, make it handle every instance | why: <why>`" in OWNERSHIP
    assert "`make it do what the answer says: <recorded question text> Answer: <recorded answer>` takes the place of `make it handle every instance`" in OWNERSHIP
    # An undecided reader's `why:` says no source answers it, which contradicts
    # the answer beside it.
    assert "and its `why:` is left out, because it says why there was no answer" in OWNERSHIP
    assert "(`phase-3d-expander-prompt.md`), one `<owned_stages>` block:" in OWNERSHIP
    assert "Lifecycle stages and single-item readers this story owns" in EXPANDER_PROMPT
    assert "each\n  reader's file goes in implementation.files and its change in tasks[]" in EXPANDER_PROMPT
    inputs = _section(EXPANDER, "## Inputs you will receive", "## Shared context files")
    assert "A line starting `reader <path>:<line>`" in inputs
    assert "put that file in `implementation.files`" in inputs
    assert "or do what the answer says when the line carries one" in inputs


def test_the_gate_question_names_what_the_auditor_cannot_see():
    gate = OWNERSHIP[OWNERSHIP.index("## The Question Every New Gate Must Answer") :]
    assert "concern 10 checks the expanded stories against the `all` readers only" in gate
    assert "it cannot see `oqDecisions[]`" in gate


# --- the auditor reports a reader no story names -------------------------------


def _concern_ten():
    start = AUDITOR.index("### 10. Single-item readers left out")
    return AUDITOR[start : AUDITOR.index("\n## ", start)]


def test_the_auditor_reports_an_all_reader_no_story_names():
    body = _concern_ten()
    assert "` | class: all`" in body
    assert "`implementation.files` or `tasks[]`" in body
    assert "Emit an `unresolved[]` entry, never a patch" in body
    assert '"single-item reader left out: <path>:<line>' in body


def test_the_auditor_spawn_counts_ten_concerns():
    assert "ten audit concerns" in AUDIT_SPAWN
    assert "its tenth, single-item readers left out, is unresolved-only" in AUDIT_SPAWN


# --- the analyzer does not ask about a listed reader again ---------------------


def test_the_analyzer_names_listed_readers_and_does_not_ask_again():
    walk = _section(ANALYZER, "## Phase 1b: Lifecycle Walk", "## Phase 2:")
    assert "**The research may already list the readers of the one.**" in walk
    assert "Do not ask about a listed reader again" in walk


# --- the rule stays general ----------------------------------------------------


def test_the_new_rules_name_no_particular_domain():
    words = re.compile(r"\b(bracket|tournament|team|podium|finals|group stage|standings)s?\b", re.IGNORECASE)
    for name, text in (("rules", RULES), ("concern 10", _concern_ten())):
        assert not words.search(text), (name, words.search(text).group(0))
