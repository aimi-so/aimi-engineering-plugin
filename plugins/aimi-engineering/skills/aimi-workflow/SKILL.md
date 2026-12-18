---
name: aimi-workflow
description: Use Aimi's workflow instructions in Codex for brainstorming, planning, executing, reviewing, PR preparation, and the design commands.
---

# Aimi workflows in Codex

Resolve the plugin root from this file's path. It is the parent of `skills/`.
When a direct skill names a command, use that command. Otherwise, choose the
command below from the user's request. Read the command and its
linked references as needed. Preserve the workflow's artifact schemas, gates,
worktree ownership, dependency ordering, and handoff instructions.

| Request | Workflow file relative to the plugin root |
| --- | --- |
| Brainstorm | `commands/brainstorm.md` |
| Deepen plan | `commands/deepen.md` |
| Plan | `commands/plan.md` |
| Execute stories | `commands/execute.md` |
| Next action | `commands/next.md` |
| Open or update a pull request | `commands/open-pr.md` |
| Review | `commands/review.md` |
| Validate a reported bug | `commands/validate-bug.md` |
| Design audit, craft, critique, polish, or shape | `commands/design/<action>.md` |

For status or model setup, use the corresponding installed Codex skill. If the
user requests initialization, run `version` and `models-prompt-check` with the
CLI below. Offer model setup when the latter returns `prompt`.

Before starting story execution, run the bundled `status --counts-only`
command to check that the selected task file is readable and has the current
execution schema. If the task file is missing or invalid, report the error
and stop before creating worktrees.

## Run the workflow in Codex

- Set `AIMI_HOST=codex` and `AIMI_PLUGIN_DIR` to the absolute plugin root on
  each CLI invocation. Replace any shell snippet that reloads the CLI from a
  Claude cache with the absolute path to `scripts/aimi-cli.sh` as
  `$AIMI_CLI`. For model setup, use the Codex setup skill in place of an
  automatic `detect-models` call in a shared workflow.
- Treat the user input after the direct skill mention as `$ARGUMENTS`. Keep the
  original flags and use the command’s own rules for missing arguments.
- Resolve every `CLAUDE_PLUGIN_ROOT` reference to the absolute plugin root.
  For shell examples that interpolate the variable, set it to the plugin root
  on that shell invocation.
- Use the available Codex file, terminal, search, patch and user-input tools.
  Follow **Interactive decisions** below for every `AskUserQuestion`.
- For Codex story execution (including nested coordinators and next), read
  `skills/aimi-workflow/story-recovery.md` before preparing the first wave.
  Apply it before classifying worker results, marking failures or cleaning up.
- Before each delegation, use the category specified by the command's
  AGENT_MODELS entry. Run
  `python3 "$AIMI_PLUGIN_DIR/scripts/codex-agent.py" CATEGORY WORKDIR --dispatch-plan`.
  This checks get-current-models against resolve-models and reads resolve-efforts.
  Apply these rules to nested delegations too. Respect session permissions
  and user restrictions on delegation, models, subprocesses and writes.
  - Use native `spawn_agent` for all roles, including explicit models and
    efforts. The plan only prepares arguments. Pass its `spawn_args` fields
    directly to the tool alongside a unique `task_name` and `message`.
    Keep `fork_turns="none"` for fresh context. Omit inherited settings.
    Only pass `model` and `reasoning_effort` when permitted by the host.
    Check explicit settings against `list_agent_models` when available.
  - Honor explicit authorization already given for this scope. Saved settings
    alone do not grant host permissions. When the host requires an explicit
    model request and none covers this dispatch, ask once for this conversation.
    Read `get-current-models` and `resolve-efforts` for all roles together.
    Skip the model question when all settings inherit. Show the configured
    roles, models and efforts for brainstorm, planning,
    execution, review and nested agents together. Offer the configured choices
    or inheritance of the parent model and effort. Respect narrower replies,
    refusals and any host restrictions. Wait for the answer before dispatch.
  - Reuse that decision across skills and stages in this conversation only.
    Pass its scope and covered settings to fresh coordinators. Never persist
    authorization. Ask again only for changed overrides, expanded scope or a
    host requirement. For explicit inheritance add `--inherit` to every native
    `--dispatch-plan` call, including nested calls. Never silently downgrade
    an unavailable model. If catalog access is restricted, check the configured
    IDs with `list_agent_models` when available and report any unverified
    settings once per conversation.
  - In the message include the assigned task, absolute plugin root, runtime
    instructions, named agent specification when applicable, allowed files,
    tools and expected result. Native agents share the session workspace.
    Include the plan's absolute `workdir` in the message and require the
    worker to use it for all task commands and edits. Never assume a new cwd.
    Give coordinators these same rules for nested tasks. If nesting is
    unavailable, return child assignments for the parent to dispatch.
  - Use the standalone CLI only on explicit user request and when permitted.
    Replace `--dispatch-plan` with `--exec`, supply the task via stdin and
    use `--agent NAME` for a named specification. Add `--workspace-write`
    only for authorized writes. Never switch routes to bypass restrictions.
  - Preserve scope and tool limits. If blocked, unavailable or mismatched,
    stop that delegation and report the category, request and cause. Never
    retry with inherited defaults. Compare returned worker metadata or CLI
    startup model and effort with the request when available. Report missing
    evidence as unverified. A request log alone cannot confirm actual use.
  - Each story and each story expansion requires a new worker. Never use
    followup_task to assign another story, including across waves. Wait for
    results before dependent stages. Include story ID, role, route, requested
    model/effort and observed values if available in the run report.
- Before reporting completion, apply the checks in `skills/aimi-status/SKILL.md`
  to the plan being executed. A successful implementation count alone cannot
  establish final validation. Report any still-running required checks.
- For `Skill` and `/aimi:*` references, load the corresponding skill or
  workflow file from this plugin. Resolve Context7 tools from the connected
  MCP server when examples show a Claude-prefixed name. For task tracking,
  use the Aimi CLI for durable state and the available Codex planning tool
  for session progress.
- Export `AIMI_HOST=codex` for the CLI and the bundled manager at
  `$AIMI_PLUGIN_DIR/skills/git-worktree/scripts/worktree-manager.sh` on
  every invocation, including serve start, status, url and stop. Use this
  manager instead of a cached manager from another host.
- By default create phase containers through the manager in the owning
  repository's `.worktrees/<branch>`, then create each story from the
  execution root as the command specifies. Use the returned WORKTREE_PATH
  and WORKTREE_BASE and preserve the branch and ancestry checks.
- When the host requires Git worktrees under the Codex root, use the same
  manager for both phase and story creation. From the original project for
  a phase or from the phase checkout for a story, run
  `bash "$WORKTREE_MGR" create "$BRANCH" --from "$BASE" --codex`.
  For a custom absolute root supplied by the host, export
  `AIMI_CODEX_WORKTREE_ROOT` on every related call. Use the returned
  WORKTREE_PATH and WORKTREE_BASE in place of every inferred .worktrees
  path. Never derive the branch from the directory name. Reuse registered
  checkouts. Never move a live checkout or duplicate a branch.
- Follow host requirements for attachment. Pass the returned checkout path
  to the host attachment tool when required. If a host mandates its own
  creation tool, use that instead and treat the checkout as externally owned.
  Report attachment failure separately and keep the Git registration.
- Use the original repository as cwd for named install-deps, serve and
  usage operations. Keep authorized test configuration separate from source
  control. External creation skips local secrets. Use copy-env only when
  authorized. Pass the actual checkout to verify-creates --dir and the
  original project=branch to usage-env-up. Do not substitute archives.
- Merge by branch from the phase checkout. After verifying integration,
  stop the corresponding server and remove each idle Aimi-owned story by
  name from its creating checkout. Keep externally owned or chat-attached
  worktrees and report them. Never use bulk cleanup, forced Git removal or
  branch deletion as a fallback. Preserve the phase branch with --keep-branch.

## Interactive decisions

Keep the command's non-interactive and agent-mode rules. In interactive
mode the parent session owns each decision. Workers return unresolved
questions to the parent. Skip decisions the user has already supplied.

1. Show the material being decided in the conversation before opening the
   picker. Ask one question per call in the user's language, with structured
   `options` for choices. Preserve the command's actions and recommendations.
   Put a recommended choice first only when the command allows one. Page
   long lists with a “More” action if needed. Preserve free-text replies.
2. Prefer a blocking `request_user_input` when available. Otherwise use
   `request_user_input_async` with one entry in `questions`. Keep only one
   pending question. `{"accepted":true}` acknowledges delivery only.
3. Wait for an explicit user reply to that decision. With async input use
   the host's interruptible wait (e.g. `clock.sleep` when available) while
   pending. Do not end the turn merely to announce that questions were sent.
   Never treat a timeout, preselection or delivery receipt as consent.
   A clarification request keeps the decision open. Answer it, then wait.
4. If a picker is unavailable, fails, or the user cannot see it, show the
   complete question and numbered choices in chat. Also use this fallback
   if the host requires ending the turn to receive input. Accept a direct
   reply without sending a duplicate picker. Keep the gate pending across
   turns. Record the decision and advance only after a matching answer.
   Respect cancellation, changes of scope and explicit requests to defer.
