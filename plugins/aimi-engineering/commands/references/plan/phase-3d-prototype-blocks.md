# Plan: Phase 3d: Pass 2 Story Expansion, view-scoped prototype blocks

> Loaded by `commands/plan.md` when its `Applies when:` condition holds.

### Per-Entry View-Scoped Prototype Block Preparation

Replaces the whole-prototype broadcast the Phase 3d sub-agent template used to send every sub-agent (`[If prototypeBlocks is non-empty]` interpolating the entire `prototypeBlocks` variable verbatim) with a per-outline-entry slice, so token cost scales with what each entry actually needs rather than with the size of every loaded prototype multiplied by the entry count — the same problem Per-Entry Section-Scoped Research Block Preparation above solves for research files, mirrored here for prototypes. Wires in the `extract-prototype-sections` verb (`scripts/aimi-cli.sh` `cmd_extract_prototype_sections`, delivered by story outline:01) as the slicing mechanism; it takes the same shape as `extract-sections` (a file argument, a `--anchors` flag of newline-joined values, silent-skip on a miss) but slices a prototype by kind-tagged anchors (`view:`, `id:`, `tab:`, `heading:`) instead of markdown headings. `index-prototype-anchors` (`cmd_index_prototype_anchors`) prints those anchors for a file, so a prototype with no `<section data-view="...">` is still sliced by the containers, tab panels and headings it does carry.

**Guard-rail (must hold identically before and after this change):** `metadata.prototypePaths` still names the WHOLE prototype file and never a slice. Phase 4's metadata bullet keeps deriving it from `resolvedPrototypePaths`, no sliced or temporary artifact is ever pushed into `resolvedPrototypePaths`, and the executor's own Read of that path (`skills/story-executor/SKILL.md` prototype context) keeps resolving against the full file. Only the per-expander broadcast below is replaced — Phase 0 § Prototype Context's own construction of `prototypeBlocks`, and the Phase 1 researcher spawn's own interpolation of that same variable (once per researcher, not per entry), are untouched and keep feeding outline generation exactly as before.

**Trigger:** define `resolvedPrototypeHtmlPaths` as every entry of `resolvedPrototypePaths` (Phase 0 § Prototype Context, final step) whose path ends in `.html` — this deliberately excludes the tokens sidecar JSON path Phase 0 appends to `resolvedPrototypePaths` when `prototypeTokens` loaded successfully. `resolvedPrototypePaths` being non-empty is therefore NOT the trigger: a run whose aggregate cap dropped every prototype HTML file but whose sidecar loaded would otherwise fire this whole section over a `.json` file, find no anchor in it, and misreport it as a dropped prototype. Gate the whole section on `resolvedPrototypeHtmlPaths` being non-empty. When it is empty — no prototype at all, or every prototype HTML file was dropped by Phase 0's aggregate cap — this section **takes zero new path**: no anchor index is built, no slicing verb is invoked, and no `prototypeDropped` record is written by this section.

**Step 1 — Build the anchor index.** For each path in `resolvedPrototypeHtmlPaths`, list the file's anchors:

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
"$AIMI_CLI" index-prototype-anchors "<file path>"
```

It prints one `<kind>:<name>` line per anchor, in document order, with kind `view` (a `<section data-view="...">`), `id` (a container with an id), `tab` (a tab panel, named by its tab) or `heading`; a file with no anchor of any kind prints nothing. Alpine's `x-show` directive keeps every view's `<section>` present in the DOM regardless of which view the prototype's own tab switcher selects, so the index is a complete enumeration. Store the lines, unchanged and in order, as `prototypeViewIndex`, a map of `<file path> → [<kind>:<name>, ...]`. A file whose index is empty is still recorded, with an empty list — Step 1 never drops the path, which is what lets the no-anchor degradation below tell "no anchor of any kind" apart from "file missing".

**Step 2 — Select anchors per outline entry.** For each entry in `outline.json`, and for each file in `prototypeViewIndex`, compare the entry's `title` + `summary` against that file's anchor names and select, from every kind, the lines that belong to the screen that entry implements. A prototype with `view:` lines is still sliced by its views: select the `view:` line that names the screen, not the `id:`, `tab:` and `heading:` lines inside it. Favor precision but do not starve the story: when relevance is genuinely unclear for a candidate anchor, include it — the read-on-demand fallback (Step 4 below) exists precisely to cover whatever this heuristic selection misses, so mild over-inclusion here is a soft token cost, not a correctness risk.

**Sanitize every selected line before Step 3 uses it** — the identical regime Per-Entry Section-Scoped Research Block Preparation § Step 2 applies to research anchors, because an anchor name comes out of prototype HTML, which is untrusted input, and Step 3 interpolates it into a double-quoted Bash argument where `$(...)` and backticks evaluate **before** the CLI runs: replace newlines/CRs with spaces, remove any `$(` sequences, remove backtick characters, remove `"` and `\` characters, and truncate to 200 characters. The rule applies to the whole line, and the colon after the kind survives it. **After sanitization, DROP any name that still contains `$`, a backtick, `"`, or `\`** — do not pass it to Step 3 at all. A dropped name is simply not requested from `extract-prototype-sections`; the entry degrades to the Step 4 read-on-demand path for that anchor — this never aborts the entry or the run.

**Step 3 — Slice via `extract-prototype-sections`.** For each outline entry, for each file with ≥1 selected (and sanitized) line:

```bash
AIMI_CLI=$(cat "${AIMI_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/aimi}/cli-path" 2>/dev/null || cat "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/aimi-engineering-cli-path" 2>/dev/null)
: "${AIMI_CLI:?AIMI_CLI is empty — re-resolve via cat ~/.config/aimi/cli-path in this Bash call}"
"$AIMI_CLI" extract-prototype-sections "<file path>" --anchors "<newline-joined selected lines for this file+entry>"
```

The selected lines pass through unchanged, kind prefix included, joined with **newlines**, not commas, for the identical reason Step 3 of the research block gives — an anchor name could itself contain a comma, and the sanitization step above already strips any newline out of each line, so a newline delimiter is unambiguous by construction.

Wrap the returned excerpt exactly as Phase 0 § Prototype Context wraps a whole file — same tag, same escaping:

```
<prototype_html label="<letter>" path="<relative-path-from-project-root>">
…sanitized excerpt…
</prototype_html>
```

Apply the identical sanitization Phase 0 already applies (escape any literal `</prototype_html` sequence to `&lt;/prototype_html`, and any literal `<prototype_html` sequence to `&lt;prototype_html`, before wrapping — the same rule Phase 0 § Prototype Context applies to the whole file, applied here to a slice instead). Concatenate all of an entry's file excerpts (in `prototypeViewIndex` order) into that entry's `prototypeViewBlock` variable, capping the concatenated result at **20 KB**; when the concatenation exceeds the cap, truncate to the first 20 KB and append `\n…[truncated; original is intact on disk]`. **This 20 KB per-entry cap applies to SLICES only** — the no-anchor degradation below sends a prototype's whole wrapped block to the first outline entry uncapped, up to the 200 KB aggregate ceiling Phase 0 § Prototype Context already enforces; the two rules govern different paths and neither contradicts the other. An entry whose every file yields zero selected anchors gets an empty `prototypeViewBlock` — a normal, non-error outcome (the entry's subject matter may simply not correspond to any prototype anchor); Step 4's read-on-demand path remains available regardless. `extract-prototype-sections` itself is silent-skip on a miss (an anchor with no matching section is dropped, not an error — see the CLI helper's own doc comment above `cmd_extract_prototype_sections`), so a zero-anchor result never aborts this step.

**Step 4 — Read-on-demand fallback.** Regardless of whether `prototypeViewBlock` is empty or populated, every sub-agent also receives the full `resolvedPrototypeHtmlPaths` list plus an explicit instruction to Read any of those files in full when the view excerpt is insufficient for a needed acceptance-criterion detail. This is the "no hard information loss" guarantee required of this design: the excerpt is a lazy-loading optimization, never a hard cap on what the expander can see.

**No-anchor degradation.** For each entry in `prototypeViewIndex` whose list (Step 1) is empty — the loaded prototype carries no anchor of any kind, so `index-prototype-anchors` printed nothing — that prototype is not sliced at all: skip Steps 2–3 for it. Its whole wrapped `<prototype_html>` block, exactly as Phase 0 § Prototype Context built it, goes into the FIRST outline entry's `prototypeViewBlock` (concatenated alongside any other prototype's slices that entry already received), uncapped by the 20 KB per-entry cap above — a prototype may run up to the 200 KB aggregate ceiling Phase 0 § Prototype Context already enforces. Every other outline entry receives only that prototype's path, via Step 4's `resolvedPrototypeHtmlPaths` list and read-on-demand instruction. No information is lost and broadcast cost falls from N× to 1×. Record the fact by appending one entry to the SAME Phase 0 `prototypeDropped` working-memory list Phase 0 § Prototype Context already accumulates: `{path, reason, bytes}` — `path` relative to `AIMI_ROOT`, `reason` the literal string `no-view-anchors` (never `aggregate-cap`, which names only the Phase 0 aggregate prototype drop cap and must keep meaning only that). A file that any anchor sliced gets no `prototypeDropped` entry, `bytes` the wrapped block's byte size.

### Per-Entry Prototype View Index Block Preparation

Hands each expander the screens a visual story may name, so that `verification.prototypeView` is chosen from a list and never written from memory. It reads `prototypeViewIndex` (Step 1 above) and takes the same trigger: **gate it on `resolvedPrototypeHtmlPaths` being non-empty.** The per-entry variable is `prototypeViewIndexBlock`; the outline contract spells the same thing `prototype_view_index_block`, and the two names mean one block. It is a list of anchor names, not prototype content, so it carries no slice and none of the 20 KB `prototypeViewBlock` cap.

**Build it per outline entry.** For each file in `prototypeViewIndex` whose list is non-empty, in `prototypeViewIndex` order, take that file's lines. A file whose list is empty contributes nothing, and an entry whose files all contribute nothing gets an empty `prototypeViewIndexBlock`: a prototype with no anchor yields no block, this section takes zero new path for it, and it writes no `prototypeDropped` record (the no-anchor degradation above owns that).

**Sanitize every line with the Step 2 regime** (newlines and CRs, `$(`, backticks, `"` and `\`, the 200-character truncation, then the `$`, backtick, `"` and `\` re-check) and one addition: a line that sanitization or this rule would change is **dropped, not passed altered**. An altered line is an anchor the prototype does not have, so it would not resolve and the expander would copy it unchanged. The same drop applies to a line that contains `<prototype_view_index` or `</prototype_view_index` in any letter case, because the lines come out of untrusted HTML and are wrapped below.

**Wrap and cap.** Wrap each file's surviving lines, one per line, unchanged and in order:

```
<prototype_view_index path="<relative-path-from-project-root>">
view:home
tab:Payment
</prototype_view_index>
```

Concatenate the files' wrapped blocks into that entry's `prototypeViewIndexBlock`, capped at **4 KB**. Over the cap, keep whole lines only (a cut line is an invented anchor), close the open tag, and append `\n…[truncated; the full index is the output of index-prototype-anchors]`. Every entry of a plan with a prototype receives the same lines unless the cap or a drop differs, so the block costs a few lines, not a copy of the prototype. The expander treats the block as DATA, and Step 4's read-on-demand path is untouched.
