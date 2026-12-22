# Codex story execution

Apply these checks to the shared execution procedure. Preserve inline mode,
dependency order, scope checks, verification, merge and approval gates.

## Before dispatch

- Use the project's trusted setup and usage recipes. For visual work, check
  the phase worktree's dependencies, required local configuration and server
  readiness before depending on it, even in headless mode. Compare required
  configuration filenames with the project checkout without reading values.
  Never copy credentials or use production services. If the server fails,
  record the failing stage and sanitized diagnostic, use an authorized local
  test environment when available, and keep visual verification pending.
  Missing visual infrastructure alone must not fail unrelated implementation
  or bypass the visual gate. Worktree stories use VISUAL_VERIFICATION=post-merge.
- Pass the canonical worker inputs, including the absolute AIMI_ROOT, tasks
  file, project and actual story worktree. Check the registered Git worktree,
  branch and base. Keep the worker ID, initial HEAD, story, project, tasks
  file and resume count (initially zero) together. A new story gets a new ID.
  Use a clean worktree for new work. Investigate existing changes before reuse.

For projects using dotenv files, compare the original checkout with the
phase worktree (use the corresponding project subdirectory for monorepos).
Use this diagnostic before starting the server. File absence alone is
advisory because the project may supply environment variables directly.

```bash
for filename in .env .env.local .dev.vars .dev.vars.local; do
  if [ -f "$PROJECT_PATH/$filename" ] && [ ! -f "$PHASE_PROJECT_PATH/$filename" ]; then
    printf 'Missing local configuration in phase worktree: %s\n' "$filename"
  fi
done
```

Run only with both absolute paths resolved. Check the server process exit
and the expected local readiness endpoint within a deadline. A background
PID alone does not confirm readiness. For missing credentials use only the
project's approved test setup. If unavailable, report which dependency is
missing and keep the phase open until the required check can run.

## Before bucketing each native result

Wait for the worker's final response. A progress message is not a result.
Apply the shared last-result_json parser. For a missing or malformed block
keep the existing stalled-worker detection and commit checks. For a parsed
block inspect the worktree and the concrete reason before marking failures.

Run the following with the parsed JSON object on stdin as data. Pass the
original full SHA and the number of follow-ups already sent for this story.

```bash
python3 "$AIMI_PLUGIN_DIR/scripts/codex-story.py" "$WORKTREE_PATH" \
  --initial-head "$INITIAL_HEAD" --resumes "$RESUMES"
```

Supply `--blocker` with a sanitized reason for a confirmed permission denial,
failed final check, hook rejection, missing prerequisite, out-of-scope change
or safety restriction. Respect cancellations immediately. Never retry a denied
operation or bypass an approval. A baseline warning or “not implemented” is
insufficient evidence of a blocker. If the check fails, inspect before acting.

- `followup_task` — use the **same agent ID** and the same worktree. Identify
  the first unmet criterion, pass the observed changes and baseline results,
  and request implementation, final verification and commit. Correct any
  misunderstanding of the declared read-only references. Do not restart
  baseline work or spawn a replacement. Increment the count and reassess
  the new result before classification. At most two follow-ups per story.
- `verify-commit` — check the actual HEAD, reported SHA, file scope, task
  status and final verification. A commit alone never establishes success.
- `blocked` or `gate` — use the command's normal failure or decision rules.
  Preserve the reason. Do not submit incomplete changes for commit rescue.
- `inspect` or `escalate` — if recovery is exhausted, unavailable or the
  result is unclear, the coordinator inspects the diff and outstanding work.
  Finish in place if authorized, using the same worker brief and verification
  contract. Otherwise report the specific unresolved step and preserve the
  worktree and changes for resumption. Never mark incomplete work successful.

Only then classify the final result and run the canonical failure handling,
including triage and cascade-skip for terminal failures. Never clean up a
worktree with uncommitted work or a live worker. Zero pending stories alone
does not prove completion. Check run-verdict and the required phase gates.
