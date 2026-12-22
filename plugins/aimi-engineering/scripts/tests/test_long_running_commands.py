"""Pins `skills/story-executor/references/long-running-commands.md` and its readers.

The file is the one copy of how a spawned worker waits for a slow command and
what it stops before it answers. Hung `zsh -c` wait loops left by story and fix
workers (`while pgrep -f "<pattern>"`, which matches its own shell, and waits
with no deadline) held runs for hours, because a shell is not killed when the
Bash call that opened it times out or goes to the background. Every worker the
plugin spawns must read it, and there are four kinds: the story executor (wave
loop and /aimi:next, through SKILL.md), the reconcile worker, the usage fix
round and the finalize step. A fifth spawn site added without the pointer, or a
pointer dropped by a later edit, fails here.
"""

import os
import re

PLUGIN = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RULES = os.path.join(PLUGIN, "skills", "story-executor", "references", "long-running-commands.md")
NAME = "long-running-commands.md"


def _read(*parts):
    with open(os.path.join(PLUGIN, *parts), encoding="utf-8") as handle:
        return handle.read()


def _section(text, start, end):
    begin = text.index(start)
    return text[begin : text.index(end, begin + len(start))]


def test_the_rules_file_exists_beside_the_executor_brief():
    assert os.path.isfile(RULES)


def test_the_rules_say_what_ended_the_hung_loops():
    rules = _read("skills", "story-executor", "references", NAME)
    # Every wait has a deadline, and the reason is the harness, not taste.
    assert "Every wait loop has a deadline." in rules
    assert "not killed when that call times out" in rules
    # The self-matching process wait is named, with why it never ends.
    assert "Never wait on a process by its name or command line." in rules
    assert "matches the shell that runs your loop" in rules
    # Cleanup is of what the worker started, never by pattern or directory.
    assert "stop every process you started that is still running" in rules
    assert "Never `pkill` or `killall` by name, never kill by working" in rules
    # What the orchestrator owns is left running.
    assert "`visual-follow` browser session" in rules and "`usage-spawn`" in rules
    # zsh does not split an unquoted expansion.
    assert "stays ONE word in zsh" in rules


def test_the_story_executor_reads_it_as_a_guideline_and_checks_it():
    brief = _read("skills", "story-executor", "SKILL.md")
    guidelines = _section(brief, "## Project Guidelines", "Apply the output compression rules")
    assert "4. Always, `references/long-running-commands.md` beside this file" in guidelines
    checklist = brief[brief.index("## Checklist") :]
    assert "Every wait had a deadline, and no process you started is still running" in checklist


def test_the_reconcile_worker_reads_it_before_its_first_run():
    brief = _read("skills", "story-executor", "references", "reconcile-worker.md")
    may_do = _section(brief, "## What you may do", "## What you must never do")
    assert "read `" + NAME + "` beside this file and follow it" in may_do


def _spawn(text, description):
    """The Task(...) block whose description starts with `description`."""
    begin = text.index('description: "' + description)
    start = text.rindex("Task(", 0, begin)
    return text[start : text.index("\n)", begin)]


def test_the_usage_fix_round_prompt_names_it():
    loop = _read("commands", "references", "execute", "usage-validation-loop.md")
    prompt = _spawn(loop, "Usage fix r")
    assert "LONG_RUNNING_RULES = absolute path of references/" + NAME + " in" in prompt
    assert "EXECUTOR_BRIEF's directory" in prompt
    assert "read it before the first command" in prompt


def test_the_finalize_prompt_names_it():
    finalize = _read("commands", "references", "execute", "step-4-finalize.md")
    prompt = _spawn(finalize, "Finalize ")
    assert "LONG_RUNNING_RULES = absolute path of references/" + NAME + " in" in prompt
    assert "EXECUTOR_BRIEF's directory" in prompt
    assert "read it before the first command" in prompt


def test_every_executor_spawn_site_is_one_of_the_four():
    """A new spawn on the executor model is a new worker kind: give it the rules,
    then add it here."""
    found = set()
    for base in ("commands", "skills"):
        for root, _dirs, files in os.walk(os.path.join(PLUGIN, base)):
            for name in files:
                if not name.endswith(".md"):
                    continue
                path = os.path.join(root, name)
                with open(path, encoding="utf-8") as handle:
                    if re.search(r"AGENT_MODELS\.executor", handle.read()):
                        found.add(os.path.relpath(path, PLUGIN))
    assert found == {
        os.path.join("commands", "references", "execute", "step-4-wave-execution-loop.md"),
        os.path.join("commands", "references", "execute", "wave-reconcile.md"),
        os.path.join("commands", "references", "execute", "usage-validation-loop.md"),
        os.path.join("commands", "references", "execute", "step-4-finalize.md"),
    }
