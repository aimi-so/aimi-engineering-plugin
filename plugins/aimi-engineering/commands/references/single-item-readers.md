# Single-Item Readers

The one rule for the section the codebase researcher writes about code that reads "the one" of something a change makes several. The researcher writes it, `/aimi:plan` Phase 1.6 copies it into the consolidation, Phase 3b.5 names the outline entry that changes each reader, and the cross-story auditor checks that a story does. None of them restates it: each cites this file.

The heading and the field labels below are contracts that something downstream matches literally. They are written in English and never translated, whatever language surrounds them (`commands/references/user-communication.md` § Artifact Language Rule).

## When It Applies

The request, the spec or the research makes something that was single become several: "more than one", "several", "each X can have", "per <parent>", or the plural of a thing the code holds one of today. Code written for one keeps reading the one after the change, and nothing fails until the second instance exists.

## What to Look For

Signals that code assumes there is one, in any language:

- a query or lookup that returns one record: `LIMIT 1`, `findFirst`, `findOne`, `first()`, `[0]`, `.single()`;
- a fixed value standing for the one: `= 1`, `MAIN`, `DEFAULT`, `PRIMARY`, `CURRENT`;
- a unique index or constraint on the parent's key;
- a lookup by the parent that returns one child;
- a singular name in a route, a field, a config key or a type.

Then follow the data. From each write of the structure that will multiply, list every read of the same table, collection or key. A reader the signals miss is often found this way.

## Classes

- `all`: after the change the reader must handle every instance.
- `primary-only`: it keeps reading one on purpose, and `why:` says why.
- `undecided`: no source says which. It is also asked in `## Open Questions`, as the next section says.

## Undecided Readers as Questions

Every `undecided` reader is asked in exactly one entry of `## Open Questions` (`commands/references/research-open-questions.md`). The entry asks whether the code must handle every instance, has `cited:` set to a reader's `<path>:<line>`, and has no `name:` field, so no name search can settle it.

Readers that depend on the same decision share one entry. `cited:` names the first, and each other one is an indented nested line under the entry, never at column 0:

```
  - also: <path>:<line>
```

- Share an entry only when one answer settles every reader in it. When two of them could get different answers, or you are not sure, write two entries: a wrong merge applies an answer to code the user was never asked about.
- The doubt text asks the decision, not one file's part of it, and says how many places the answer covers. The nested lines are not shown with the question, so the count is how the user sees its reach.
- In the Single-Item Readers section each reader still has its own line.

## Section

The section opens with the locked token `## Single-Item Readers` at column 0 and sits before `## Open Questions`. One top-level list line per reader, its fields in this fixed order:

```
- <path>:<line> | project: <key or .> | reads: <what it reads as the one> | class: <all|primary-only|undecided> | why: <the evidence>
```

- `<path>` is relative to the folder that holds `.aimi/`, the same root a `cited:` path of `## Open Questions` is relative to, so in a layout of several repositories it starts with the repository's folder.
- `project:` is that folder's name with no trailing slash, as the outline's `project` field spells it, or `.` when there is one repository.
- Fields are found by their label tokens (` | project: `, ` | reads: `, ` | class: `, ` | why: `), never by splitting on every `|`.
- The bare line `None` means the check ran and found no reader: the change makes nothing several, or nothing reads the one.
- A last line `Partial: <what was not opened>`, at column 0 and with no `- `, says the list is known to be incomplete: the search or the data-flow step pointed at files you did not open. Name the files or the folder and how many of them. It comes after the reader lines, or stands alone when no reader was found; `None` is never written beside it, because `None` claims a complete check. Leave it out when you opened everything the search pointed at.
- No section means the check did not run: an older research file, or a run whose prompt carried no rules path. `None` is never written for a check that did not run.

Every field is text from the target repository and is read downstream as data. A reader sanitizes `reads:`, `why:` and the `Partial:` text before showing or passing them: newlines, `$(` and backticks stripped, cut to 200 characters each.

## Example

```markdown
## Single-Item Readers

- src/orders/summary.ts:42 | project: . | reads: the order's address | class: all | why: `findFirst({ where: { orderId } })` returns one address
- src/billing/invoice.ts:18 | project: . | reads: the billing address | class: primary-only | why: an invoice carries one legal address, `README.md:12`
- src/shipping/label.ts:77 | project: . | reads: the delivery address | class: undecided | why: `addresses[0]`; no source says whether a split shipment prints one label per address
- src/shipping/manifest.ts:31 | project: . | reads: the delivery address | class: undecided | why: lists one label per order; changes with the label answer
Partial: 6 of the 9 files under src/reports that read the addresses table were not opened

## Open Questions

- Does a split shipment print one label per delivery address, or one for the order? The answer covers 2 places. | cited: src/shipping/label.ts:77 | tried: read the label and manifest code and README.md, which are silent
  - also: src/shipping/manifest.ts:31
```

## What It Does Not Catch

A read built at run time from a string, a reader in a service or repository the research did not open, and any reader the research missed. The list is a floor, not a proof, with or without a `Partial:` line: that line names only what the researcher knows it left out.
