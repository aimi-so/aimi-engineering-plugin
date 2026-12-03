# Research Open Questions

The one rule for the section a research file leaves its unsettled doubts in. The research agents write it, the doubt check reads it, and `/aimi:plan` and `/aimi:brainstorm` read what the check leaves. None of them restates it: each cites this file.

The heading and the field labels below are contracts that something downstream matches literally. They are written in English and never translated, whatever language surrounds them (`commands/references/user-communication.md` § Artifact Language Rule).

## Heading

The section opens with the locked token `## Open Questions`, in English, at column 0. A reader counts it with `grep -c '^## Open Questions'`, the same way `## Verified` is counted. A translated heading counts zero, silently: the doubts under it are then never seen, and nothing reports it.

The section runs to the next `## ` heading or the end of the file.

## Entry line

One top-level list line per doubt: a line starting `- ` or `* ` at column 0. Its fields come in this fixed order:

1. The doubt text.
2. ` | cited: <path>[:<line>]`, or ` | cited: none` when no file backs the doubt.
3. ` | tried: <what was tried>`.
4. Optional ` | name: <identifier>`, used only for a doubt about whether or where a name exists.

Fields are found by their label tokens (` | cited: `, ` | tried: `, ` | name: `), never by splitting on every `|`. A `tried:` value may therefore hold a `|`, such as a pipeline. The doubt text never contains ` | cited: `.

Indented nested lines and continuation lines (any line that is not a list line at column 0) belong to the entry above them. They are not entries.

## Empty state

A section holding the bare line `None`, or a file with no `## Open Questions` section, has zero entries.

## Anchor

The anchor of an entry is `<basename>:OQ<n>`: `<basename>` is the file name without its path, and `<n>` is the 1-based position of the entry among all top-level entries of the section. Entries already carrying a `[resolved: ...]` or `[deferred: ...]` suffix count too.

The anchor is positional because a research file is never edited after it is written; a later correction goes to `## Verified`. It governs only the entries of this section and says nothing about `[PROMOTE-TO-OPEN-QUESTIONS]` lines elsewhere in a file.

## Example

```markdown
## Open Questions

- Does the retry wrapper survive the queue rewrite? | cited: src/queue/retry.ts:41 | tried: grep -rn "withRetry" src | head -5 | name: withRetry
  - a second search under the old module path found nothing either
- Which timeout applies to batch jobs? | cited: none | tried: read config/jobs.yml, which lists two values
  the second value is commented out with no reason given
- Is the export endpoint rate limited? | cited: docs/api.md:88 | tried: read the cited page, which is silent on limits
```

The first entry is `<basename>:OQ1` and carries a piped `tried:` value, a `name:` field and one nested line. The second is `OQ2` and carries one continuation line. The third is `OQ3`.
