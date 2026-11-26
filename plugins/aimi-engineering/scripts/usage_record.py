#!/usr/bin/env python3
"""The usage-validation record: its vocabulary, its checks and how one is built.

WHY THIS IS A MODULE OF ITS OWN
===============================

Two writers store the same record in two places by scope: roadmap.py's
`record-usage-validation` writes a phase's `phases[].usageValidation`, and
tasks.py's `usage-validation-record` writes a flat run's
`metadata.usageValidation`. Each used to carry its own copy of the constants,
the --findings-json parser, the flag checks, the accepted-findings carry-over,
the cap and the build, kept equal by hand. This module is the one copy; it
imports only the standard library and sanitize.py, the way sanitize.py itself is
shared, so neither writer owns the rule and neither imports the other.

A writer does three things with it, in this order:

1. `parse_request(argv, prefix)` before the document is read, so every
   vocabulary refusal happens without opening the file. `prefix` is the
   writer's own `Error: <verb>: ` text, so each refusal keeps its message.
2. Read the document and find the stored record (the previous one, or None).
3. `build_record(request, previous)` and act on its decision: `("write",
   record)` replaces the stored record; `("keep", previous)` changes nothing.

THE ONE RECORD A WRITE DOES NOT REPLACE
=======================================

A stored `failing` record says the product was used and severe problems were
left open. A later `skipped` with kind `unable-to-evaluate` learned nothing about
the product (the environment did not come up, the verdict could not be read), so
it must not replace that record: doing so would let a phase or a run close with
the findings still open. The writer keeps the `failing` record and answers
`{"kept": "failing", ...}` at exit 0. Every other write still replaces it: a
judged verdict (`passed`, a new `failing`) and a skip a person chose
(`not-applicable`, `disabled-by-operator`) are the ways out.

ONE PART PER VALIDATOR
======================

A write that names `--validator usage|agent-consumer` stores that validator's
outcome as its own part, `validators.<name>`, and recomputes the top-level
`status`, `kind`, `reason`, `rounds` and `review` from the parts, so the gates,
`usage-validation-get` and `unverified-screens` keep reading one
`{status, kind, reason}`. A write without `--validator` is the whole-record
replacement it always was, a stored `validators` field included. The kept-failing
rule applies per part. A stored record with no `validators` field is read as the
`usage` part, so a legacy failing record is never turned into a passed one by an
agent-consumer write.
"""

import json
import re
import sys
import time

from sanitize import rm_sanitize


STATUSES = ("passed", "failing", "skipped")
KINDS = ("not-applicable", "unable-to-evaluate", "disabled-by-operator")
FINDING_STATUSES = ("open", "fixed", "accepted")
REASON_MAXLEN = 2000
FINDING_REASON_MAXLEN = 500
FINDINGS_MAX = 200
FINDING_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
VALIDATORS = ("usage", "agent-consumer")
# The strongest kind first: a combined skip names the kind of the part that
# says the most about the product not having been judged.
KIND_STRENGTH = ("unable-to-evaluate", "disabled-by-operator", "not-applicable")
# The charter-id prefix of each validator's findings, so a part write can tell
# its own findings from the other validator's.
VALIDATOR_KEY_PREFIX = {"usage": "CH-", "agent-consumer": "AG-"}


def _die(message):
    sys.stderr.write(message + "\n")
    sys.exit(1)


def _flag(argv, name):
    if name in argv:
        i = argv.index(name)
        if i + 1 < len(argv):
            return argv[i + 1]
    return None


def parse_findings(raw, prefix):
    """Parse and check --findings-json: {key: {status, reason?}}. Dies naming the flag."""
    try:
        parsed = json.loads(raw)
    except ValueError:
        _die(prefix + "--findings-json is not valid JSON")
    if not isinstance(parsed, dict):
        _die(prefix + "--findings-json must be a JSON object")
    findings = {}
    for key, entry in parsed.items():
        if not FINDING_KEY.match(key):
            _die(prefix + "--findings-json key is not allowed: " + key)
        if not isinstance(entry, dict) or entry.get("status") not in FINDING_STATUSES:
            _die(
                prefix + "--findings-json entry '" + key + "' needs a status of "
                + "|".join(FINDING_STATUSES)
            )
        reason = entry.get("reason")
        if reason is not None and not isinstance(reason, str):
            _die(prefix + "--findings-json reason of '" + key + "' must be a string")
        clean = rm_sanitize(reason, FINDING_REASON_MAXLEN) if reason else ""
        if entry["status"] == "accepted" and not clean.strip():
            _die(prefix + "--findings-json entry '" + key + "' is accepted and needs a reason")
        built = {"status": entry["status"]}
        if clean.strip():
            built["reason"] = clean
        findings[key] = built
    return findings


def parse_request(argv, prefix):
    """Every vocabulary rule of a record write, before any document is read.

    Returns the request a later build_record turns into a record. Dies with the
    writer's own prefix on the first rule broken. The request carries a
    `validator` key only when --validator was given."""
    validator = None
    if "--validator" in argv:
        validator = _flag(argv, "--validator")
        if validator not in VALIDATORS:
            _die(prefix + "--validator must be one of " + "|".join(VALIDATORS) + ", got: " + str(validator or ""))
    status = _flag(argv, "--status")
    if status not in STATUSES:
        _die(prefix + "--status must be one of " + "|".join(STATUSES) + ", got: " + str(status or ""))
    kind = _flag(argv, "--kind") if "--kind" in argv else None
    if kind is not None and kind not in KINDS:
        _die(prefix + "--kind must be one of " + "|".join(KINDS) + ", got: " + kind)
    if status == "skipped" and kind is None:
        _die(prefix + "--kind is required with --status skipped")
    if status != "skipped" and kind is not None:
        _die(prefix + "--kind is only allowed with --status skipped")
    raw_reason = _flag(argv, "--reason")
    clean_reason = rm_sanitize(raw_reason, REASON_MAXLEN) if raw_reason else ""
    if status in ("failing", "skipped") and not clean_reason.strip():
        _die(prefix + "--reason is required with --status " + status)
    rounds = 0
    if "--rounds" in argv:
        raw_rounds = _flag(argv, "--rounds")
        if raw_rounds is None or not re.fullmatch(r"[0-9]+", raw_rounds):
            _die(prefix + "--rounds must be a non-negative integer, got: " + str(raw_rounds or ""))
        rounds = int(raw_rounds)
    findings = {}
    if "--findings-json" in argv:
        findings = parse_findings(_flag(argv, "--findings-json") or "", prefix)
    request = {
        "status": status,
        "kind": kind,
        "reason": clean_reason if clean_reason.strip() else "",
        "review": _flag(argv, "--review"),
        "rounds": rounds,
        "findings": findings,
    }
    if validator is not None:
        request["validator"] = validator
    return request


def _stored_parts(previous):
    """The stored record's parts by validator name. A record with no
    `validators` field is the `usage` part: the one validator that existed
    before parts did."""
    if not isinstance(previous, dict):
        return {}
    stored = previous.get("validators")
    if isinstance(stored, dict):
        return {name: part for name, part in stored.items() if isinstance(part, dict)}
    legacy = {"status": previous.get("status")}
    for key in ("kind", "reason", "review"):
        if previous.get(key):
            legacy[key] = previous[key]
    legacy["rounds"] = previous.get("rounds") if isinstance(previous.get("rounds"), int) else 0
    return {"usage": legacy} if legacy["status"] in STATUSES else {}


def keeps_failing(request, previous):
    """True when the stored failing record is the one this request would
    replace and the request is an unable-to-evaluate skip: a write that learned
    nothing about the product. With a validator the record in question is that
    validator's stored part; without one it is the whole record."""
    if request["status"] != "skipped" or request["kind"] != "unable-to-evaluate":
        return False
    validator = request.get("validator")
    if validator is None:
        return isinstance(previous, dict) and previous.get("status") == "failing"
    stored = _stored_parts(previous).get(validator)
    return stored is not None and stored.get("status") == "failing"


def build_part(request):
    """One validator's part: {status, kind?, reason?, review?, rounds}."""
    part = {"status": request["status"]}
    if request["kind"] is not None:
        part["kind"] = request["kind"]
    if request["reason"]:
        part["reason"] = request["reason"]
    if request["review"]:
        part["review"] = request["review"]
    part["rounds"] = request["rounds"]
    return part


def combine_parts(parts, writing_part, previous):
    """The top-level fields recomputed from the parts, in record key order.

    `status` is failing when any part is, else passed when any part passed, else
    skipped with the strongest kind. `reason` joins `<name>: <reason>` of the
    parts that carry the combined status and kind and is left out for passed.
    `rounds` is the largest part's. `review` is the writing part's when it has
    one, otherwise the stored record's."""
    known = [(name, parts[name]) for name in VALIDATORS if name in parts]
    statuses = [part.get("status") for _, part in known]
    if "failing" in statuses:
        status = "failing"
    elif "passed" in statuses:
        status = "passed"
    else:
        status = "skipped"
    kind = None
    if status == "skipped":
        kinds = [part.get("kind") for _, part in known if part.get("kind") in KIND_STRENGTH]
        kind = min(kinds, key=KIND_STRENGTH.index) if kinds else None
    combined = {"status": status}
    if kind is not None:
        combined["kind"] = kind
    if status != "passed":
        joined = "; ".join(
            name + ": " + part["reason"]
            for name, part in known
            if part.get("status") == status and part.get("kind") == kind and part.get("reason")
        )
        if joined:
            combined["reason"] = joined[:REASON_MAXLEN]
    review = writing_part.get("review") or (previous.get("review") if isinstance(previous, dict) else None)
    if review:
        combined["review"] = review
    rounds = [part.get("rounds") for _, part in known if isinstance(part.get("rounds"), int)]
    combined["rounds"] = max(rounds) if rounds else 0
    return combined


def build_record(request, previous):
    """The decision for one stored record: ("keep", previous) when a stored
    failing record must survive (see the module docstring), otherwise
    ("write", record) with the previous record's accepted findings that the
    request does not restate carried over, capped at FINDINGS_MAX entries."""
    if keeps_failing(request, previous):
        return "keep", previous

    validator = request.get("validator")
    own_prefix = VALIDATOR_KEY_PREFIX.get(validator) if validator else None
    merged = dict(request["findings"])
    previous_findings = previous.get("findings") if isinstance(previous, dict) else None
    if isinstance(previous_findings, dict):
        for key, entry in previous_findings.items():
            if key in merged or not isinstance(entry, dict):
                continue
            # A part write drops the writer's own unrestated entry unless it was
            # accepted, and leaves the other validator's alone.
            if entry.get("status") == "accepted" or (own_prefix and not key.startswith(own_prefix)):
                merged[key] = entry
    merged = dict(list(merged.items())[:FINDINGS_MAX])
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    if validator:
        parts = _stored_parts(previous)
        parts[validator] = build_part(request)
        record = combine_parts(parts, parts[validator], previous)
        record["validators"] = parts
        if merged:
            record["findings"] = merged
        record["recordedAt"] = now
        return "write", record

    record = {"status": request["status"]}
    if request["kind"] is not None:
        record["kind"] = request["kind"]
    if request["reason"]:
        record["reason"] = request["reason"]
    if request["review"]:
        record["review"] = request["review"]
    record["rounds"] = request["rounds"]
    if merged:
        record["findings"] = merged
    record["recordedAt"] = now
    return "write", record


def kept_answer(previous, request):
    """The stdout object of a write that kept a stored failing record."""
    requested = {"status": request["status"], "kind": request["kind"], "reason": request["reason"]}
    if request.get("validator"):
        requested["validator"] = request["validator"]
    return {"kept": "failing", "requested": requested, "usageValidation": previous}
