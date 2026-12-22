---
name: review
description: Review an Aimi pull request, branch or latest changes using parallel reviewers and synthesize findings.
---

# Aimi review

In Codex, resolve the plugin root as the parent of this skill's `skills/`
directory. Read `skills/aimi-workflow/SKILL.md` from that root and apply its
Codex runtime instructions. Run the canonical `commands/review.md`
procedure with the input following this skill mention as `$ARGUMENTS`.
Keep all applicable gates and use native `spawn_agent` with the runtime
`--dispatch-plan` settings for each authorized delegation.

Accept a PR number, GitHub URL, branch name, `latest`, or no target.
Follow the command's target resolution and review scope. For authorized
parallel reviews use the `review` category for reviewers, `research` for
the learnings researcher and `design` for applicable design checks.
Wait for the required results before synthesizing findings.
