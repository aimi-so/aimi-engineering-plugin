---
name: aimi-setup-models
description: Configure Aimi's Codex model and reasoning effort for research, review, design, workflow and executor roles.
---

# Aimi model setup for Codex

Resolve the plugin root as the parent of the `skills/` directory containing this
file. Use the absolute path to `scripts/aimi-cli.sh` in that root as `$AIMI_CLI`.

Run the following commands with the normal environment for the current Codex
installation:

```bash
AIMI_HOST=codex bash "$AIMI_CLI" list-models
AIMI_HOST=codex bash "$AIMI_CLI" get-current-models
AIMI_HOST=codex bash "$AIMI_CLI" resolve-efforts
```

The catalog query can fall back to the bundled Codex models when the profile
is read-only. Mention when this fallback is used. Custom profile models can
still be entered by ID.

## Model picker

Show the current assignments in a short summary. Then invoke the Codex
user-input tool immediately, one question at a time, in this order:
research, review, design, workflow, executor. Use the tool's structured
`options` field. Put actual model IDs from the catalog in the option labels
so the user can select them without typing.

Start with the configured model, if any, and model IDs from the catalog in
catalog order. Include `inherit` to use the Codex client or project default.
If the catalog exceeds the tool's option limit, use the last option for
“More models” and page through the remaining choices for the same role.
The first page must show a concrete model when the catalog contains one.
Accept a manually entered model ID for any role. Advance to the next role
only after a model or `inherit` is selected.

When the user-input tool is unavailable, ask in chat. When the catalog is
empty, offer the existing assignments, `inherit`, and manual entry.
A response such as “use inherit for all five roles” supplies all five
choices. Continue to the write step once the choices are collected.

If the user wants to adjust reasoning effort, query each distinct selected model:

```bash
AIMI_HOST=codex bash "$AIMI_CLI" effort-options --model "$MODEL"
```

Use the same structured picker for the supported levels and `inherit`. When a category's model is
`inherit`, its reasoning effort also inherits. Leave effort flags out for
unchanged choices.

Write only after collecting the user's choices. Pass each value as its own
quoted shell argument.

```bash
AIMI_HOST=codex bash "$AIMI_CLI" detect-models \
  --research "$RESEARCH" --review "$REVIEW" --design "$DESIGN" \
  --workflow "$WORKFLOW" --executor "$EXECUTOR"
```

If the write is blocked because the Aimi config directory is outside the
sandbox's writable roots, request approval to rerun the exact write command
with the values already selected. After a successful write, use
`get-current-models` and `resolve-efforts` to verify the saved choices.

The write also accepts `--research-effort`, `--review-effort`,
`--design-effort`, `--workflow-effort`, and `--executor-effort`.
Report the saved values and any warnings. Claude Code and OpenCode retain
their own assignments in the same file.
