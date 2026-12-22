#!/usr/bin/env python3
"""Surface Aimi's workflow context hint in the Codex client."""

import json
import os
from pathlib import Path
import re
import sys

from hook_utils import safe_hook


WORKFLOW = re.compile(r"^\s*\$(?:aimi-engineering:)?(?:aimi-workflow|brainstorm|plan|execute)(?:\s|$)")
DEFAULT_THRESHOLD = 100_000
TAIL_BYTES = 1_048_576


def latest_context_tokens(path):
    with Path(path).open("rb") as transcript:
        size = transcript.seek(0, os.SEEK_END)
        transcript.seek(max(0, size - TAIL_BYTES))
        lines = transcript.read().splitlines()

    for line in reversed(lines):
        if b'"token_count"' not in line:
            continue
        try:
            record = json.loads(line)
            event = record.get("payload") or {}
            if record.get("type") != "event_msg" or event.get("type") != "token_count":
                continue
            usage = (event.get("info") or {}).get("last_token_usage") or {}
            tokens = usage.get("total_tokens")
            if type(tokens) is int:
                return tokens
        except (UnicodeError, ValueError, AttributeError):
            continue
    return 0


@safe_hook
def main(event):
    if os.environ.get("AIMI_CONTEXT_GUARD", "").lower() == "off":
        return
    if not WORKFLOW.match(event.get("prompt") or ""):
        return
    transcript = event.get("transcript_path")
    if not transcript or not Path(transcript).is_file():
        return
    try:
        threshold = int(os.environ.get("AIMI_CONTEXT_HINT_TOKENS", ""))
    except ValueError:
        threshold = DEFAULT_THRESHOLD
    if threshold <= 0:
        threshold = DEFAULT_THRESHOLD
    tokens = latest_context_tokens(transcript)
    if tokens >= threshold:
        print(json.dumps({
            "systemMessage": (
                f"Aimi: this session already holds about {tokens // 1000}k tokens. "
                "Aimi keeps workflow state in .aimi/. Start a fresh session or "
                "compact the conversation to reduce context before the next workflow."
            ),
        }))


if __name__ == "__main__":
    main()
