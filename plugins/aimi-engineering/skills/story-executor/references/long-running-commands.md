# Long-Running Commands

How a worker the plugin spawns waits for a slow command, and what it stops before it
reports. This is the one copy of these rules: the story executor, the reconcile worker, the
usage fix round and the finalize step all read this file.

The rules exist because the shell a Bash call opens is not killed when that call times out or
is moved to the background. A wait that never ends keeps running after you have answered. It
holds every process that waits on it, and its run, for hours.

## Wait with a deadline, always

- **Run a check in the foreground, bounded, when it fits in one Bash call.** Give the Bash
  call a timeout that fits the command. When the host has `timeout` (`gtimeout` on macOS with
  coreutils), wrap the command in it, with fewer seconds than the Bash call's own limit, so
  the command ends before the call does: `timeout 540 <command> > "<log>" 2>&1; echo "exit=$?"`.
  Exit 124 means the deadline ended it; report that rather than waiting longer.
- **Every wait loop has a deadline.** A `while` or `until` that waits counts its attempts and
  stops when they run out:
  `n=0; until grep -q '^done' "<log>" || [ "$n" -ge 60 ]; do n=$((n+1)); sleep 5; done`.
  Then check which of the two ended it. Never write a loop whose only exit is the thing you
  are waiting for.
- **Never wait on a process by its name or command line.** `pgrep -f "bun test"` also
  matches the shell that runs your loop, because that shell's own command line holds the
  pattern, so `while pgrep -f "bun test"; do sleep 5; done` never ends. Wait on what the
  command itself leaves: its exit status in the foreground, a line it writes to its log, or
  the PID you recorded when you started it (`kill -0 <pid>`, inside a loop with a deadline).
- **A command that must outlive one Bash call starts in the background with its PID
  recorded.** Use your Bash tool's background option when it has one, and wait for its
  completion notice instead of polling. Otherwise start it as
  `<command> > "<log>" 2>&1 & echo $! > "<pid file>"`, the pid file named like your other
  scratch files.

## Stop what you started, before you answer

- Before you write your result, stop every process you started that is still running: each
  PID you recorded and each background task you launched. `kill -0 <pid>` tells you it is
  still there; `kill <pid>` stops it.
- Stop only what you started. Never `pkill` or `killall` by name, never kill by working
  directory, and never kill a process you found in a process list: a sibling worker's suite,
  the person's own terminal and the orchestrator's server can all match the same pattern.
- Leave what the orchestrator owns running: the dev server it started for you, the
  `visual-follow` browser session and any process `usage-spawn` started. They outlive your
  work on purpose, and the orchestrator stops them.

## The shell may be zsh

An unquoted `$VAR` holding several words stays ONE word in zsh, so `for f in $FILES` runs
once, with the whole list. Write a list one item per line and read it with
`printf '%s\n' "$FILES" | while IFS= read -r f; do <command> "$f"; done`, or name the items
literally. Quote every expansion.
