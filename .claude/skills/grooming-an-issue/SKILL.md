---
name: grooming-an-issue
description: How to groom a handed-over GitHub issue in this repository before any branch is cut — read what it points at, rewrite the title, description and labels in place with gh issue edit, and report the grooming back. Use whenever an issue number or a feature description is handed over.
---

# Grooming a handed-over issue

An issue arrives as a note to self, not as a specification. Before any branch is
cut, read it, investigate what it points at, and rewrite it in place:

```bash
gh issue view <n>
gh issue edit <n> --title "…" --body-file <path> --add-label "…" --parent <umbrella>
```

## What the rewritten issue contains

**Title** — states the outcome, prefixed like a commit: `Feat:`, `Fix:`,
`Chore:` or `Research:`. An issue that holds sub-issues carries ☂️ **before**
that prefix — `☂️ Research: how parallel agent sessions stay off each other's
branches` — from the moment its first child is attached, and keeps it after the
last one closes.

**Description** — in this order:

1. The original wording, kept **verbatim**, under an `## Original request`
   heading. Typos and all: it is the record of what was asked.
2. The actual scope, as investigation found it.
3. A **Done when** line naming how the issue is verified — something that can be
   checked, not a feeling of completeness.

Anything inferred rather than stated is marked as an assumption, so a wrong
guess is visible instead of buried.

**Labels** — applied from the existing set (`gh label list`). Create a new label
only when nothing fits.

**`bug` is what makes a `Fix:` a bug ticket**, and it goes on one whose subject
is code behaving wrongly. A `Fix:` that corrects a document, a comment or a line
of prose takes `documentation` instead — nothing misbehaved there, a sentence was
wrong. The label is load-bearing: `feature-lifecycle` step 3 reads it to decide
whether a reproduction test is written before the fix, so an unlabelled bug skips
that step without anyone noticing.

**Parent** — `--parent <research issue>` when the issue implements a decision
from an accepted ADR, which is the issue whose work produced it. An issue that
descends from no decision is left parentless: a theme minted to hold one issue
explains nothing, so `no:parent-issue` is a list to read, not a list to empty.
What an issue *waits for* is `--add-blocked-by`, which is many-to-many; a parent
is not, and an issue may have only one.

Attaching a parent later is the other half of filing a follow-up set, so it ends
the same way — `uv run python scripts/check_issue_umbrellas.py`, which is what
notices an orphan, a missing ☂️ or an umbrella closed early.
→ `.claude/skills/feature-lifecycle/SKILL.md`, *A research issue is different*,
for what it reports and what each exit code means.

## Reading what it points at is part of grooming

If the issue points at something — a failing build, another repository, a linked
PR, an ADR — read it. What it turns out to say belongs in the description. That
is usually where the scope changes: what looks like one line of work is often a
different problem than the title suggests.

## Report the grooming back before starting

Say what the issue now claims, what changed from the original note, and which
assumptions were marked. A misread is caught while it is still cheap. Then the
work follows the groomed issue.

## A research issue

Groom it the same way, but its **Done when** names an ADR: `docs/adr/NNNN-*.md`
merged with `Status: Accepted`, answering the questions the issue raises, with a
rejected-alternatives section and the condition that would reopen each one. No
implementation starts before that ADR is accepted. What the ADR then opens, and
when the research issue itself closes, is `feature-lifecycle`, steps 5 and 7.
