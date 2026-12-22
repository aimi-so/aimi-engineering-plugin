#!/usr/bin/env python3
"""models.json document logic for aimi-cli.sh -- its readers and its writer.

WHY THIS FILE EXISTS, AND WHAT IT IS ALLOWED TO DO
==================================================

One module per document, the split roadmap.py and tasks.py already made. This
one is `~/.config/aimi/models.json`, which is neither of theirs: it is GLOBAL
rather than per-project, it carries its own schemaVersion 2.0 and its own
host-keyed shape, and its verbs have a never-fail contract no tasks verb has --
`resolve-models` prints valid JSON and returns 0 on every failure path there
is. Folding it into tasks.py, already 3400 lines about a per-project file,
would blur the one thing that file's name currently tells a reader.

aimi-cli.sh keeps the shell-shaped work: flag parsing, `_aimi_config_dir` and
`_aimi_models_config_path`, the `opencode` binary probe, the `stat` mtime read
and the models-oc-cache-<mtime>.txt read/write, the per-host prompt marker, the
TTY prompt, and the python3 check itself. This file owns what a verb then
computes over the document it was handed on stdin. One crossing per invocation,
no lock, and NOTHING HERE OPENS models.json OR WRITES A FILE -- including for
the writer: `detect-models` hands the existing document in on stdin and gets
the merged one back on stdout, and aimi-cli.sh's `write_aimi_models_config`
puts it on disk under the mktemp + chmod 0600 + mv discipline that already owns
that half.

THE WRITER DOES NOT DEGRADE, AND THAT IS THE ONE PLACE IT PARTS FROM THE FOUR
READERS. Each reader answers what it already promises when python3 is missing
-- all-inherit, all-null, `prompt`, the built-in list -- because refusing would
break every command on a python3-less OpenCode host. A writer has no such
answer available. Writing the current host's five values alone IS the 1.97.2
regression, and writing nothing while returning 0 tells /aimi:setup-models the
config was saved when it was not. So `detect-models` calls `check_python3` and
refuses at exit 1 before it touches anything, which is precisely what its only
two callers already handle: setup-models.md says "if detect-models exits
non-zero, report the error verbatim and STOP -- the config file was not
written."

WHAT THE PORT COLLAPSED -- THE WRITER
-------------------------------------

`cmd_detect_models` carried the models.json assembly TWICE, verbatim: once in
its flag branch and once in its default branch, forty-odd lines each. They are
twins because one was COPIED OVER THE OTHER to repair 1.97.2, where the default
branch built a fresh `{schemaVersion, categories:{<current host>:{...}}}` with
`jq -n` and dropped the inactive host's models on every invocation. Collapsing
that pair into a rebuild is not a simplification of the duplication; it is the
shipped defect, re-introduced.

`merge_models_document` is what makes the two one, and its SIGNATURE is the
enforcement: it takes the existing document as a parameter, so a rebuild is not
expressible in it without visibly ignoring an argument. What it preserves is
narrower than "the other host's table" and counter-intuitively so, and all
three halves of that are deliberate -- see the function's own docstring.

WHAT THE PORT COLLAPSED -- THE READERS
--------------------------------------

The verb it exists for is `cmd_resolve_models`, whose comment claimed a single
jq pass and whose body then made THREE jq calls over the same in-memory value:
one tagged every invalid entry by prefixing the literal "INVALID\\t" onto the
model id, one stripped the tag back off to build the clean result, and one
re-read the tagged value to emit the warnings through a `while IFS=$'\\t' read
-r _cat _val` loop. The delimiter existed for exactly one reason -- a value
crossing a process boundary is a string, and a string needs a separator. It had
already been changed once, from "=" to tab, after a model id containing "="
truncated a message; the comment recording that change is gone with the rest.

In Python the config is parsed once and the three questions are three
expressions over one list of (category, model, valid) tuples. There is no
delimiter, so no id can collide with one -- including the id beginning with
"INVALID\\t" that would have been silently rewritten to "inherit".

WHERE jq AND PYTHON PART COMPANY
--------------------------------

jq reads a STREAM of values rather than one document, `//` fires on false as
well as null, `==` is typed, and it aborts with its own status on a shape it
cannot handle. Each is reproduced deliberately below -- parse_stream,
read_categories, jq_equal, and JqAbort -- and the two places fidelity costs
something are recorded case by case in tests/golden_from_jq.json's
`models_read_cases`, whose `_comment_models_read` names all twelve findings.

The writer has to match jq on the way OUT as well, byte for byte, because what
it prints is what lands in the file /aimi:setup-models reads back. Two places
json.dumps and jq disagree, and both are handled where they arise rather than
papered over: U+007F, which jq escapes as \\u007f and json.dumps emits raw
(_emit_pretty), and the non-finite double, which jq prints as null and
json.dumps writes as the bare token NaN (jq_finite). A corpus of quote,
backslash, newline, tab, non-ASCII and control-character ids in
`models_write_cases` is what proves the rest of the escaping already agreed.

EFFORTS. Beside each category's model a host table may carry
`efforts.<category>`: a reasoning level on Claude Code (EFFORT_LEVELS) or a
variant name of the category's model on OpenCode. Only non-`inherit` values are
stored. `read_efforts` reads them without ever raising, and `op_detect` applies
the effort flags on top of the stored ones. op_detect now reads ONE more input
besides stdin: `--catalog-file`, a file aimi-cli.sh wrote holding the text of
`opencode models --verbose` (argv is too small for it, ~60 KB). The file is
only given on OpenCode, and only when an effort is being set or already stored;
this module still opens nothing else and writes nothing.

ONE THING THIS FILE DOES NOT DO: extract jq_numbers. tasks.py's import comment
says the jq-semantics helpers should follow sanitize.py into a module of their
own once a THIRD module needs them, and this is that third module. Doing it
here would rewrite two other files inside a commit whose whole claim is that
nothing moved; it is a commit of its own, exactly as sanitize.py was.
"""

import json
import re
import sys

# The jq semantics prior slices already solved, imported from whichever module
# owns each one rather than copied. jq_index is `.key` including its null-
# indexes-to-null rule and its abort on anything else; jq_index_in is `index`
# over an array; jq_equal is jq's TYPED `==`, which is why a schemaVersion
# written as the number 2.0 is rejected where the string "2.0" is accepted;
# jq_numbers is jq's number rendering, which prints 1e3 as 1000; _emit_compact
# is one JSON value with no spaces at all, which is what these two verbs print.
from roadmap import jq_numbers
from tasks import (
    MalformedTasks,
    _emit_compact,
    jq_equal,
    jq_index,
    jq_index_in,
    jq_tostring,
)

# The five categories, in the order the resolution jq built them, which is the
# order their warnings come out in.
CATEGORIES = ("research", "review", "design", "workflow", "executor")

# The reasoning levels Claude Code accepts, case-sensitive. `inherit` means "no
# effort parameter on the spawn".
EFFORT_LEVELS = ("inherit", "low", "medium", "high", "xhigh", "max")

# An OpenCode variant name. fullmatch, never `$`, which would admit a trailing
# newline.
_VARIANT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")

_ECHO_LIMIT = 40

# The v1.0 rejection, in Portuguese, ONE literal emitted at BOTH of its sites.
# It was written twice in aimi-cli.sh -- once in resolve-models, once in
# get-current-models -- and the two copies are what the byte-for-byte contract
# was about. The bytes are unchanged at both sites; only the second copy is
# gone. `/aimi:setup-models` matches on "schema 1.0".
SCHEMA_OBSOLETO = "schema 1.0 obsoleto — re-rode aimi-cli detect-models"

# POSIX [:space:] in the C locale, which is what BOTH trims agreed on: bash's
# ${var#${var%%[![:space:]]*}} idiom in _normalize_model_id, and the
# sub("^[[:space:]]+";"")/sub("[[:space:]]+$";"") pair the tagging jq applied to
# the candidate. Python's bare .strip() also eats U+00A0 and friends, which
# neither of them did.
_SPACE = " \t\n\r\f\v"

# The two doubles jq will not print as numbers. Spelled once, read by jq_finite.
_INF = float("inf")


class JqAbort(Exception):
    """Where jq stopped evaluating and took its exit status with it.

    ONE shape reaches it now: `has("models")` on a document that is not an
    object, which aimi-cli.sh caught in `|| _schema_ok="reject"` and turned
    into the v1.0 rejection -- so a bare string, a number or a null document is
    reported as an obsolete schema. schema_rejected catches it there.

    The second shape was "INVALID\\t" + a non-string, which nothing caught at
    all: that jq call's stderr went to /dev/null and its assignment was bare,
    so `set -euo pipefail` killed the shell with jq's own status and both
    streams empty. That was D1. The port reproduced it and the commit after
    repaired it -- validate refuses a non-string the way it refuses every other
    unusable value -- so normalize's raise is now a contract about ITS input
    rather than a path any config can reach.
    """


def parse_stream(text):
    """Every JSON value in the text, in order -- jq reads a STREAM, not one.

    A models.json holding two concatenated documents runs the verb twice and
    prints two lines (rm-dois-documentos-cc), and a whitespace-only file yields
    ZERO values, which is the "empty result" branch. Raises ValueError on the
    first thing that is not a value, which is where jq's parse error was.

    Not tasks.load_docs: that one takes a PATH and owns the read. Here the
    config arrives on stdin because aimi-cli.sh has already read it to decide
    whether it was empty, and reading it a second time is the shape this port
    exists to remove.
    """
    decoder = json.JSONDecoder()
    docs = []
    index = 0
    while True:
        while index < len(text) and text[index] in " \t\r\n":
            index += 1
        if index >= len(text):
            return docs
        value, index = decoder.raw_decode(text, index)
        docs.append(value)


def normalize(value):
    """One model id, trimmed at the ENDS only -- never internally.

    'son net' must stay 'son net' and be refused, not repaired into the valid
    alias 'sonnet'. Raises JqAbort for anything that is not a string, which is
    where jq's sub() aborted -- kept as a contract about this function's input
    rather than as a live path, since validate now refuses a non-string before
    reaching here.
    """
    if not isinstance(value, str):
        raise JqAbort("cannot trim " + type(value).__name__)
    return value.strip(_SPACE)


def schema_verdict(doc):
    """jq's `if (has("models") or (.schemaVersion // "") != "2.0")`.

    `has` answers only for an object, so a bare string, a number or a null
    document aborts here rather than being judged -- and the abort is what
    aimi-cli.sh turned into the rejection.
    """
    if not isinstance(doc, dict):
        raise JqAbort("has() on " + type(doc).__name__)
    if "models" in doc:
        return "reject"
    version = doc.get("schemaVersion")
    if version is None or version is False:
        version = ""
    return "ok" if jq_equal(version, "2.0") else "reject"


def schema_rejected(docs):
    """The verdict aimi-cli.sh compared against the literal string "reject".

    It compared jq's WHOLE output, so a two-document file whose first half is
    v1.0 answers "reject\\nok" and is not rejected at all. Reproduced rather
    than tidied: it is the same stream rule as everything else here.
    """
    try:
        verdicts = [schema_verdict(doc) for doc in docs]
    except JqAbort:
        return True
    return "\n".join(verdicts) == "reject"


def read_categories(doc, host):
    """`.categories[$host][$cat] // null`, then "" -> null, for all five.

    Three jq rules, all load-bearing and all recorded in the corpus: indexing
    null yields null (an absent `categories` key gives five nulls, not an
    error), indexing anything else ABORTS (`categories` as a string is the only
    way to reach the "malformed JSON" message), and `//` fires on false as well
    as null, so `false` reads as unset where `0` does not.
    """
    categories = jq_index(doc, "categories", "")
    table = jq_index(categories, host, ".categories")
    values = {}
    for category in CATEGORIES:
        value = jq_index(table, category, ".categories[" + host + "]")
        if value is None or value is False or jq_equal(value, ""):
            value = None
        values[category] = value
    return values


def valid_set(raw):
    """The host's valid ids, normalized and de-blanked -- jq's $valid_list.

    aimi-cli.sh's _host_valid_models has already normalized every entry; doing
    it again here is not a second rule, it is the same one applied to the other
    side of the membership question, which is what stops a padded entry on
    either side from deciding the answer. An EMPTY set means "no valid set
    available" (no `opencode` binary, or one that printed nothing) and the
    caller skips validation entirely -- the fail-safe that keeps a configured
    value usable rather than refusing it against a set nobody could produce.
    """
    return [entry for entry in (line.strip(_SPACE) for line in raw.split("\n")) if entry]


def validate(values, valid, verb, host_name, host_qualifier):
    """The three questions the INVALID-tab scaffolding used to carry as a string.

    One pass over (category, model) yields all three answers at once: what the
    clean result is, which entries were invalid, and what to warn about. The
    empty id and the literal `inherit` are accepted silently -- an id that is
    all whitespace normalizes to "" and lands there, which is why it degrades
    without a warning.
    """
    resolved = {}
    warnings = []
    for category, value in values.items():
        # A NON-STRING IS AN INVALID ID, NOT AN EMERGENCY. This is the D1
        # repair: `true`, `5`, `{}` and `["opus"]` used to reach the tag
        # concatenation, which is a type error on a non-string, and take the
        # whole shell down with jq's exit 5 and both streams empty --
        # contradicting the one thing this verb promises. It is refused the
        # way every other unusable value is refused, and rendered the way jq
        # rendered a non-string in a message: its compact JSON form.
        if not isinstance(value, str):
            resolved[category] = "inherit"
            warnings.append(_not_valid(jq_tostring(value), verb, host_name,
                                       host_qualifier, category))
            continue
        model = normalize(value)
        if model == "" or model == "inherit":
            resolved[category] = "inherit"
        elif jq_index_in(valid, model) is not None:
            resolved[category] = model
        else:
            resolved[category] = "inherit"
            warnings.append(_not_valid(model, verb, host_name, host_qualifier, category))
    return resolved, warnings


def _not_valid(model, verb, host_name, host_qualifier, category):
    """The refusal line, in ONE place, whatever made the value unusable.

    Its wording and its stream are contract -- part2 matches it literally and
    /aimi:setup-models' operator reads it -- so the repair that added a second
    caller made it a function rather than a second copy.
    """
    return ("Warning: " + verb + ": model '" + model + "' is not valid for "
            + host_name + " host (" + host_qualifier + "category: " + category
            + "), falling back to inherit")


def warn(line):
    sys.stderr.write(line + "\n")


def emit_fallback(fallback):
    """The literal aimi-cli.sh owns, printed back verbatim.

    It is passed in rather than spelled here because bash needs it anyway --
    for the missing file, the empty file and the python3-absent degrade, none
    of which reach this file -- and one literal cannot disagree with itself.
    """
    sys.stdout.write(fallback + "\n")
    return 0


def jq_finite(value):
    """jq's rendering of a double it cannot print as a number: null.

    jq PARSES `NaN` -- it is not a parse error, so a config carrying one takes
    the merge branch like any other -- and then prints it as null
    (dm-nan-cc). Python's json parses it too and json.dumps writes back the
    bare token NaN, which is not JSON and which jq itself would refuse to read
    on the next call. A reader echoing one back is one thing; a WRITER emitting
    one has corrupted the file it exists to maintain.

    Separate from jq_numbers rather than folded into it: that one is roadmap's,
    imported by three modules now, and answers the ordinary half (2.0 prints as
    2, 1e3 as 1000). This is the half only a writer has to care about.
    """
    if isinstance(value, float) and (value != value or value in (_INF, -_INF)):
        return None
    if isinstance(value, dict):
        return {key: jq_finite(item) for key, item in value.items()}
    if isinstance(value, list):
        return [jq_finite(item) for item in value]
    return value


def merge_models_document(existing, host_key, categories):
    """The ONE assembly, where aimi-cli.sh carried two verbatim copies of it.

    THE EXISTING DOCUMENT IS A PARAMETER, and that is the point of the
    signature rather than an implementation detail: a rebuild -- the defect
    that shipped as 1.97.2, where the no-flag branch wrote a fresh
    `{schemaVersion, categories:{<current host>:{...}}}` and dropped the
    inactive host's models on every run -- cannot be written here without
    visibly ignoring an argument.

    WHAT IT PRESERVES IS NARROWER THAN "the other host's sub-table", and the
    narrowness is deliberate, because today's merge is itself a rebuild that
    happens to keep one key. The jq was `{schemaVersion: "2.0", categories:
    ((.categories // {}) + {($host_key): {...}})}`, so:

      - `categories.<other host>` survives. This is the whole point.
      - `schemaVersion` is force-written to "2.0" even over a document that
        said "1.0" -- a v1.0 file is silently upgraded in place by any write.
      - EVERY OTHER TOP-LEVEL KEY IS DISCARDED, because the object is built
        fresh and only `.categories` is merged into it.
      - The current host's own sub-table is REPLACED wholesale, not merged, so
        an extra key inside it does not survive either.

    All four are pinned by cases in `models_write_cases`. Widening any of them
    to a deep merge would be an unrequested behaviour change; narrowing them is
    1.97.2 again.

    `existing` is None for the fresh-create branch -- no file, an empty one, or
    one that does not parse -- which is the same expression with nothing to
    carry over, and is why aimi-cli.sh's second jq had no reason to exist.
    """
    carried = {}
    if existing is not None:
        # `.categories` -- null indexes to null, anything that is not an object
        # aborts, which is where "Cannot index array with string" came from.
        carried = jq_index(existing, "categories", "")
        # `//` fires on false as well as null, the same asymmetry every reader
        # in this file inherits.
        if carried is None or carried is False:
            carried = {}
        if not isinstance(carried, dict):
            # jq's `string ("nope") and object ({...}) cannot be added`. The
            # status is reproduced; the message was the engine's.
            raise MalformedTasks(
                "categories: cannot add " + type(carried).__name__ + " to an object")
    return {
        "schemaVersion": "2.0",
        "categories": {**carried, host_key: categories},
    }



def _echo(value):
    """A value as a message shows it: JSON-quoted, cut at about 40 characters."""
    try:
        text = json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        text = repr(value)
    if len(text) > _ECHO_LIMIT:
        text = text[:_ECHO_LIMIT] + "..."
    return text


def variant_name_valid(value):
    return isinstance(value, str) and _VARIANT_RE.fullmatch(value) is not None


def _host_name(host):
    return {"claudeCode": "Claude Code", "codex": "Codex"}.get(host, "OpenCode")


def _effort_valid(value, host):
    if host == "claudeCode":
        return value in EFFORT_LEVELS
    return variant_name_valid(value)


def read_efforts(doc, host, verb="resolve-efforts"):
    """The host's stored efforts as (efforts, warnings); it never raises.

    `efforts` always has the five CATEGORIES keys, each a validated string or
    "inherit". Absent, null, false, "" and whitespace-only are UNSET and say
    nothing; any other non-string, or a string outside the host's set, reads as
    "inherit" with one warning. A container that is not an object reads as all
    "inherit" with one warning. It does not go through read_categories, so a
    malformed efforts container can never disturb a model read.
    """
    efforts = {category: "inherit" for category in CATEGORIES}
    warnings = []
    container = None
    try:
        categories = doc.get("categories") if isinstance(doc, dict) else None
        table = categories.get(host) if isinstance(categories, dict) else None
        container = table.get("efforts") if isinstance(table, dict) else None
    except Exception:  # defensive: the contract is that this never raises
        container = None
    if container is None or container is False:
        return efforts, warnings
    host_name = _host_name(host)
    if not isinstance(container, dict):
        warnings.append("Warning: " + verb + ": efforts for " + host_name
                        + " host is not an object (" + _echo(container)
                        + "), reading every category as inherit")
        return efforts, warnings
    for category in CATEGORIES:
        value = container.get(category)
        if value is None or value is False:
            continue
        if isinstance(value, str):
            trimmed = value.strip(_SPACE)
            if trimmed == "":
                continue
            if _effort_valid(trimmed, host):
                efforts[category] = trimmed
                continue
        warnings.append("Warning: " + verb + ": effort " + _echo(value)
                        + " is not valid for " + host_name + " host (category: "
                        + category + "), falling back to inherit")
    return efforts, warnings


def catalog_variants(text):
    """`opencode models --verbose` -> {model_id: [variant, ...]}, or None.

    The text is, per model, an id line `provider/model` and then a multi-line
    JSON object whose `variants` keys are the names. Catalog order is kept; a
    model with no `variants` maps to []; a name outside the variant pattern is
    omitted with one stderr note. None when the text is empty or holds no
    parseable model.
    """
    if not isinstance(text, str) or text.strip() == "":
        return None
    decoder = json.JSONDecoder()
    catalog = {}
    position = 0
    length = len(text)
    while position < length:
        end_of_line = text.find("\n", position)
        if end_of_line == -1:
            end_of_line = length
        model_id = text[position:end_of_line].strip()
        position = end_of_line + 1
        if model_id == "" or model_id.startswith(("{", "}", '"')):
            continue
        cursor = position
        while cursor < length and text[cursor] in " \t\r\n":
            cursor += 1
        if cursor >= length or text[cursor] != "{":
            continue
        try:
            body, stop = decoder.raw_decode(text, cursor)
        except ValueError:
            continue
        position = stop
        variants = body.get("variants") if isinstance(body, dict) else None
        names = []
        if isinstance(variants, dict):
            for name in variants:
                if variant_name_valid(name):
                    names.append(name)
                else:
                    warn("Note: detect-models: catalog variant " + _echo(name)
                         + " of " + model_id + " is not a valid variant name; omitted")
        catalog[model_id] = names
    return catalog or None


def read_or_fall_back(verb, host, config_file, fallback):
    """The read both reader verbs make, and the two refusals both of them share.

    resolve-models and get-current-models differ in exactly two places -- what
    an unset category becomes, and whether the empty stream warns -- and in
    nothing else. Everything up to that point is one rule with one set of
    messages, so it is written once: parse the stream, judge the schema, index
    the five categories per document. Returns the per-document category maps,
    or None having already printed the branch's warning AND the fallback,
    which is what makes the caller's `return 0` correct.
    """
    try:
        docs = parse_stream(sys.stdin.read())
    except ValueError:
        docs = None
    if docs is None or schema_rejected(docs):
        warn("Warning: " + verb + ": " + SCHEMA_OBSOLETO)
        emit_fallback(fallback)
        return None

    # MalformedTasks alone, because jq_index is the only thing that can stop
    # this read and that is what it raises. The verdict above is where a
    # JqAbort comes from, and schema_rejected has already caught it.
    try:
        return [read_categories(doc, host) for doc in docs]
    except MalformedTasks:
        warn("Warning: " + verb + ": models config file is malformed JSON or "
             "failed to parse: " + config_file)
        emit_fallback(fallback)
        return None


# ---------------------------------------------------------------------------
# The verbs
# ---------------------------------------------------------------------------


def op_resolve(argv):
    """resolve-models: five categories to concrete ids, or to `inherit`.

    Never fails, with nothing left to qualify that: every branch below prints
    valid JSON and returns 0. The one input that used to contradict it -- a
    non-string category value, D1 -- is refused in validate now rather than
    aborting the shell at exit 5 with both streams empty.
    """
    verb = "resolve-models"
    config_file = _flag(argv, "--config-file") or ""
    fallback = _flag(argv, "--fallback") or ""
    host = _flag(argv, "--host") or ""
    host_name = _flag(argv, "--host-name") or ""
    host_qualifier = _flag(argv, "--host-qualifier") or ""
    valid = valid_set(_flag(argv, "--valid") or "")

    values = read_or_fall_back(verb, host, config_file, fallback)
    if values is None:
        return 0

    if not values:
        warn("Warning: " + verb + ": empty result from models config: " + config_file)
        return emit_fallback(fallback)

    # Nothing is printed until every document has been answered, because the
    # jq this replaces built its whole tagged value in a command substitution
    # before the shell printed anything -- so a document that aborts takes the
    # output of the ones before it with it.
    results = []
    warnings = []
    for entry in values:
        if not valid:
            results.append({c: ("inherit" if v is None else v) for c, v in entry.items()})
            continue
        resolved, lines = validate(
            {c: ("inherit" if v is None else v) for c, v in entry.items()},
            valid, verb, host_name, host_qualifier,
        )
        results.append(resolved)
        warnings.extend(lines)

    for line in warnings:
        warn(line)
    for result in results:
        _emit_compact(jq_numbers(result))
    return 0


def op_resolve_efforts(argv):
    """resolve-efforts: the host's stored efforts, five keys, never failing.

    Efforts never go through read_categories for their own read, so a
    malformed container cannot reach a model read. On OpenCode a variant needs
    a model: a category whose stored model is unset, blank, `inherit` or not a
    string reads `inherit` whatever variant is stored. The verb never lists
    models, so an invalid stored model that resolve-models would reduce to
    inherit keeps its variant here; the consumer rule (variant only with a
    model) covers it.
    """
    verb = "resolve-efforts"
    config_file = _flag(argv, "--config-file") or ""
    fallback = _flag(argv, "--fallback") or ""
    host = _flag(argv, "--host") or ""

    try:
        docs = parse_stream(sys.stdin.read())
    except ValueError:
        warn("Warning: " + verb + ": models config file is malformed JSON or "
             "failed to parse: " + config_file)
        return emit_fallback(fallback)
    if not docs:
        warn("Warning: " + verb + ": empty result from models config: " + config_file)
        return emit_fallback(fallback)

    doc = docs[0]
    efforts, warnings = read_efforts(doc, host, verb)
    if host != "claudeCode":
        try:
            models = read_categories(doc, host)
        except MalformedTasks:
            models = {}
        for category in CATEGORIES:
            model = models.get(category)
            if (not isinstance(model, str) or normalize(model) in ("", "inherit")):
                efforts[category] = "inherit"
    for line in warnings:
        warn(line)
    _emit_compact({category: efforts[category] for category in CATEGORIES})
    return 0


def op_effort_options(argv):
    """effort-options (OpenCode): the variants one model defines, from stdin.

    stdin is the text of `opencode models --verbose` (no document is involved).
    `null` plus one warning when the catalog cannot be had; `[]` for a model
    that lists no variants or is absent from the catalog.
    """
    model = _flag(argv, "--model") or ""
    catalog = catalog_variants(sys.stdin.read())
    if catalog is None:
        warn("Warning: effort-options: the variant catalog is unavailable "
             "(opencode models --verbose gave nothing usable); no variants can be offered")
        _emit_compact(None)
        return 0
    _emit_compact(list(catalog.get(model, [])))
    return 0


def op_current(argv):
    """get-current-models: the same read, with JSON null where resolve says
    "inherit".

    The asymmetry is deliberate and must not be unified: /aimi:setup-models has
    to tell "not configured" apart from a literal `inherit` override, and only
    null says the first. This verb does not validate at all, so a value
    resolve-models would refuse comes straight back -- a non-string included,
    which is why D1 never reached this side of the file.
    """
    verb = "get-current-models"
    config_file = _flag(argv, "--config-file") or ""
    fallback = _flag(argv, "--fallback") or ""
    host = _flag(argv, "--host") or ""

    values = read_or_fall_back(verb, host, config_file, fallback)
    if values is None:
        return 0

    # The empty stream lands here SILENTLY, where resolve-models warns. The two
    # verbs' last-resort branches differ by exactly one line to stderr and both
    # are contract; gcm-so-espacos-cc and rm-so-espacos-cc are the same input.
    if not values:
        return emit_fallback(fallback)

    for entry in values:
        _emit_compact(jq_numbers(entry))
    return 0


def op_prompt_check(argv):
    """models-prompt-check: `skip` or `prompt`, and nothing else.

    aimi-cli.sh has already answered the two file questions (no config, or an
    empty one, both `prompt`) and has already looked for the per-host marker;
    what is left is the document's own half.
    """
    host = _flag(argv, "--host") or ""
    marker = (_flag(argv, "--marker") or "0") == "1"

    try:
        docs = parse_stream(sys.stdin.read())
    except ValueError:
        docs = None
    if docs is None or schema_rejected(docs):
        sys.stdout.write("prompt\n")
        return 0

    # jq's own answer was compared against the literal "true", so a
    # two-document file answers "true\ntrue" and falls through to the marker --
    # mpc-dois-documentos-cc, where one of those documents alone says skip.
    try:
        answers = ["true" if _host_configured(doc, host) else "false" for doc in docs]
        configured = "\n".join(answers) == "true"
    except MalformedTasks:
        # aimi-cli.sh's `|| _has_config="false"`, which then falls through to
        # the marker rather than to `skip` -- mpc-categories-string-cc.
        configured = False

    if configured or marker:
        sys.stdout.write("skip\n")
    else:
        sys.stdout.write("prompt\n")
    return 0


def _host_configured(doc, host):
    """jq's `(.categories[$host] // {}) as $h | [...] | map(select(...)) | length > 0`.

    Same `//` asymmetry as read_categories, and it is visible: a category set
    to 0 counts as configured (mpc-valor-zero-cc answers skip) and one set to
    false does not (mpc-valor-false-cc answers prompt).
    """
    categories = jq_index(doc, "categories", "")
    table = jq_index(categories, host, ".categories")
    if table is None or table is False:
        table = {}
    for category in CATEGORIES:
        value = jq_index(table, category, ".categories[" + host + "]")
        if value is None or value is False:
            continue
        if jq_equal(value, ""):
            continue
        return True
    return False


def _emit_pretty(value):
    """One JSON value in jq's default shape: two-space indent, one newline.

    Not `_emit_compact`: the two spellings coexist in this CLI and both are
    contract. resolve-models and get-current-models print compact objects that
    part1 matches literally; detect-models prints what jq printed, and it is
    that text -- not a re-serialization of it -- that write_aimi_models_config
    puts on disk for /aimi:setup-models to read back.

    The replace is the ONE character where json.dumps and jq disagree. jq
    escapes U+007F as \\u007f; json.dumps escapes only below U+0020 and emits
    DEL raw. It is safe as a text substitution because DEL is not a structural
    JSON character, so every occurrence in the output is inside a string
    literal. Everything else -- the quote, the backslash, \\n, \\t, the other
    control characters, non-ASCII -- was checked against jq over the whole
    range and already agreed; dm-flags-controle-cc is what pins this one.
    """
    text = json.dumps(value, indent=2, ensure_ascii=False)
    sys.stdout.write(text.replace("\x7f", "\\u007f") + "\n")


def _stored_model(doc, host, category):
    """The model on disk for one category, trimmed, or None. Never raises."""
    categories = doc.get("categories") if isinstance(doc, dict) else None
    table = categories.get(host) if isinstance(categories, dict) else None
    value = table.get(category) if isinstance(table, dict) else None
    return value.strip(_SPACE) if isinstance(value, str) else None


def _refuse(category, value, why):
    warn("Error: detect-models: --" + category + "-effort value " + _echo(value)
         + " " + why + "; nothing was written")
    return 1


def apply_efforts(doc, host_key, categories, given, catalog):
    """The effort rules for one document: (efforts-to-store, refusal).

    `given` maps category -> trimmed value for the flags actually passed;
    `catalog` is catalog_variants' answer, or None when it is unavailable.
    Returns ({category: value} for non-inherit values only, None) or (None, 1)
    after printing the refusal.
    """
    stored, warnings = read_efforts(doc, host_key, "detect-models")
    for line in warnings:
        warn(line)
    claude = host_key == "claudeCode"
    kept = {}
    for category in CATEGORIES:
        model = categories[category]
        if category in given:
            value = given[category]
            if claude:
                if value not in EFFORT_LEVELS:
                    return None, _refuse(category, value, "is not one of "
                                         + ", ".join(EFFORT_LEVELS))
            elif not variant_name_valid(value):
                return None, _refuse(category, value, "is not a valid variant name")
        else:
            value = stored[category]
        if claude or value == "inherit":
            if value != "inherit":
                kept[category] = value
            continue
        # OpenCode, a variant to place.
        if model == "inherit":
            warn("Notice: detect-models: category " + category + " has model inherit, "
                 "so its effort " + _echo(value) + " is written as inherit")
            continue
        if catalog is not None:
            defined = catalog.get(model, [])
            if value not in defined:
                if category in given:
                    return None, _refuse(category, value, "is not a variant of model "
                                         + model)
                warn("Notice: detect-models: category " + category + " variant "
                     + _echo(value) + " is not defined by model " + model
                     + "; effort dropped to inherit")
                continue
        elif category not in given and model != _stored_model(doc, host_key, category):
            warn("Notice: detect-models: category " + category + " variant "
                 + _echo(value) + " dropped to inherit: model changed to " + model
                 + " and the variant catalog was unavailable")
            continue
        kept[category] = value
    return kept, None


def op_detect(argv):
    """detect-models: the merged document on stdout, for bash to write.

    The five values arrive already normalized and already validated by
    aimi-cli.sh -- flag mode routes each through `_normalize_model_id` and
    `_model_id_valid_for_host`, and default/interactive mode picks them from
    the host's own list -- so nothing here judges an id. This half is the
    document rule and only that. The efforts are the exception: they are judged
    here (apply_efforts), because the rules need the final models, the stored
    document and the catalog together.

    jq READ A STREAM here too, and the two edges that follow from it are both
    pinned. A config holding two concatenated documents is merged twice and
    both results are written (dm-dois-documentos-cc). A whitespace-only config
    is non-empty, so it takes the merge branch, and jq's stream over it holds
    ZERO values -- so nothing is printed and what lands on disk is a lone
    newline (dm-so-espacos-cc). That is data loss, it predates this port, and
    it is carried across unchanged rather than quietly repaired inside a commit
    that claims delta zero.

    Nothing is printed until every document has merged, the same rule
    op_resolve follows: a stream whose second document aborts must take the
    output of the first with it, because the shell captured jq's whole output
    in a command substitution before writing anything.
    """
    host_key = _flag(argv, "--host-key") or ""
    categories = {name: (_flag(argv, "--" + name) or "") for name in CATEGORIES}
    # `name in argv`, not truthiness: an empty value differs from an absent flag.
    given = {}
    for name in CATEGORIES:
        if "--" + name + "-effort" in argv:
            given[name] = (_flag(argv, "--" + name + "-effort") or "").strip(_SPACE)

    catalog = None
    catalog_file = _flag(argv, "--catalog-file")
    if catalog_file:
        try:
            with open(catalog_file, encoding="utf-8", errors="replace") as handle:
                catalog = catalog_variants(handle.read())
        except OSError:
            catalog = None

    text = sys.stdin.read()
    docs = None
    if text != "":
        try:
            docs = parse_stream(text)
        except ValueError:
            docs = None
    # No file, an empty one, or one that does not parse: bash's `jq -n` branch,
    # which is this same expression with nothing to carry over.
    if docs is None:
        docs = [None]

    try:
        merged = []
        for doc in docs:
            kept, refusal = apply_efforts(doc, host_key, categories, given, catalog)
            if refusal:
                return refusal
            table = dict(categories)
            if kept:
                table["efforts"] = kept
            merged.append(merge_models_document(doc, host_key, table))
    except MalformedTasks as exc:
        # jq aborted here with its own message and its own status 5, and the
        # shell's bare assignment carried that 5 out as the verb's exit status.
        # The STATUS is what a caller reads and it is reproduced exactly; the
        # wording was the engine's, so this one is ours and is named field by
        # field in test_models.py's KNOWN_DIVERGENCES_WRITE. Four inputs reach
        # it: a document that is an array or a string, and a `.categories` that
        # is a string, in either mode. Nothing is written on any of them.
        warn("Error: detect-models: the existing models config cannot be merged ("
             + str(exc) + "); nothing was written")
        return 5

    for document in merged:
        _emit_pretty(jq_numbers(jq_finite(document)))
    return 0


def op_list(argv):
    """list-models: the host's model list, as a JSON array.

    `jq -R . | jq -s .` and nothing more -- the ids arrive already normalized
    from _host_valid_models, which is what makes every id the picker OFFERS an
    id resolve-models ACCEPTS. Only the OpenCode branch gets here: Claude Code's
    answer is a constant and aimi-cli.sh prints it without crossing at all.
    """
    lines = sys.stdin.read().split("\n")
    # `jq -R` reads LINES, so a trailing newline is a terminator and not an
    # empty entry -- but an empty line in the MIDDLE is one, which is what the
    # normalization upstream exists to have already removed.
    if lines and lines[-1] == "":
        lines.pop()
    json.dump(lines, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

_OPS = {
    "resolve": op_resolve,
    "current": op_current,
    "detect": op_detect,
    "prompt-check": op_prompt_check,
    "resolve-efforts": op_resolve_efforts,
    "effort-options": op_effort_options,
    "list": op_list,
}


def _flag(argv, name):
    if name in argv:
        index = argv.index(name)
        if index + 1 < len(argv):
            return argv[index + 1]
    return None


def main(argv):
    """No arm here catches JqAbort, and that is the D1 repair's other half.

    The port kept one, mapping it to jq's exit 5 with both streams empty. There
    is no longer anything to map: the only value that reached it is refused in
    validate now, and every other JqAbort is caught where it is raised --
    schema_rejected's, which is the v1.0 rejection. An arm that cannot fire is
    a place a later regression could hide quietly at exit 5, which is the exact
    failure this pair of commits is about.
    """
    if len(argv) < 2 or argv[1] not in _OPS:
        sys.stderr.write("Usage: models.py <" + "|".join(sorted(_OPS)) + "> [flags]\n")
        return 2
    return _OPS[argv[1]](argv[2:])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
