# 7. The research issue is the umbrella, and native sub-issues carry it

- **Status:** Accepted
- **Date:** 2026-09-30
- **Issue:** #77
- **Supersedes:** nothing. ADR 0003 decided how an agent is steered, ADR 0006 decided
  which branch it works on. This decides how the issues it files stay findable.
- **Amended:** 2026-09-30, hours after acceptance and before any follow-up was worked. **D6
  is reversed** and **D11 is new**, both on the maintainer's instruction. The first version
  of D6 let a closed research issue keep taking children; an umbrella now stays open until
  its last child closes. D6 states what was decided first and why it changed, and
  *Alternatives considered* keeps the rejected reading with the condition that would reopen
  it.
- **Amended:** 2026-10-09 under #217. **D9's "exact rather than heuristic" is retracted**, and
  the step that reads the body is rewritten. The window was five lines; measured over 120
  issues it saw 39 of the 76 that name an ADR, and its one finding was a false positive. D9
  below is the corrected text.

## Context

#77 asks whether follow-up issues that are "in the same boat" should get an umbrella
issue that records which issues share a theme, kept current as new ones appear.

The question has a factual answer in this repository, because the situation it describes
has already happened four times.

### The follow-up sets that exist

Four accepted ADRs have produced a set of follow-ups, nineteen issues in all. Each child
says so in its own first two lines — `Implements **D3** of ADR 0003`,
`From **ADR 0004** (#52)`, `Opened by docs/adr/0005-platform-ui-frontend.md`. That string is
present in all nineteen, and it is the only link that exists in every case.

| ADR | Research issue | The set it opened | Set named in the ADR's *Consequences* | Set named in a comment on the research issue |
|---|---|---|---|---|
| 0001 | #12 | — (no set filed) | no | no |
| 0002 | #23 | — (no set filed) | no | no |
| 0003 | #40 | #42, #43, #44, #45, #46, #47 | no | no |
| 0004 | #52 | #56, #57, #58, #59 | no | **yes** — a table mapping each to its D-number |
| 0005 | #8 | #60, #61, #62, #63, #64 | no | no |
| 0006 | #66 | #69, #70, #71, #73 | **yes** | yes — but it lists only #69, #70, #71 |

Measured on 2026-09-30 against the tracker, not reconstructed from the ADRs:
`gh api repos/:owner/:repo/issues/8 --jq .comments` returns `0`.

Two rows of that table are the whole argument.

**Row 0005.** Five issues were opened from that ADR's decisions and the set is recorded
**nowhere on the parent side** — not in the ADR, not on #8. To answer "what is left from
the platform UI decision?" today, the only method is a full-text search for `ADR 0005`
across every issue body and then a state check on each hit. The link exists, and it points
one way only: child → parent, in prose.

**Row 0006, and the four-versus-three in it.** #66's comment lists #69, #70 and #71. #73
was filed later the same day, when working #69 turned up a worktree cleanup order that
ADR 0006 D8 had not described. It implements D8, it says so in its body, and it was never
added to the comment. The list was accurate when written and stale within the hour.

That is exactly the failure #77 describes — *"when things in the same topic gets added it
gets added there as well"* — and it is not hypothetical. It happened in this repository,
on this date, in the most recently established convention, which is two ADRs old.

### The mechanism is already on this repository

Verified against the tracker and the installed `gh` 2.101.0, not against documentation:

| What | Result |
|---|---|
| `POST /repos/:owner/:repo/issues/66/sub_issues` with `sub_issue_id` | `201`, and the child is attached |
| the parent's `gh issue view` | gains `sub-issues:` and `sub-issues-completed: 0/1` |
| the child's `gh issue view` | gains `parent: MichaelWeinhold/home_monitoring#66` |
| a **closed** parent taking an **open** child | accepted — #66 is `CLOSED` and the count still rendered |
| a second parent for the same child | `422` — *"Sub issue may only have one parent"* |
| `gh issue create --parent <n>` | exists, alongside `--blocked-by` and `--blocking` |
| `gh issue edit <parent> --add-sub-issue <n>` | exists |
| `gh issue list --search 'no:parent-issue'` | works — returned the 13 issues without a parent |
| `gh issue list --search 'has:sub-issue'` | works — returned #66 alone |
| `gh issue list --json number,parent,subIssuesSummary` | works — `parent` and `completed`/`total` per issue |
| `gh issue list --search 'parent-issue:#66'` (and `:66`, and the full `owner/repo#66`) | **empty in all three spellings** — the targeted qualifier does not resolve through this API |
| `gh issue edit 63 --add-blocked-by 60` | works, and shows as `blocking:` on #60 — the relation is visible from both ends |
| `GET .../issues/63/dependencies/blocked_by` | returns a **list**, so dependencies are many-to-many |

Documented limits, from the REST reference: 100 sub-issues per parent, eight levels of
nesting. Both are far above anything this repository will reach.

Every probe above was made on real issues and removed afterwards; `#66` and `#63` are back
to no relations, confirmed.

### What the request is not asking for

`docs/TASK_MODEL.md` has a `project` field described as "your grouping concept, whatever
it turns out to be". That is the briefing agent's own task store and has nothing to do
with this. **Assumption**, recorded in #77: "same boot" is *same boat*, not the Pi's boot
sequence.

## Decision

### D1 — The umbrella is the research issue. No new kind of issue is invented

A theme here is not a mood, it is an ADR. Every follow-up set in the table above was
generated by one accepted decision, and the issue that carried that decision already
exists, already has the right title, and is already the thing every child's body points
at. **It becomes the parent.**

So the umbrella is not created — it is promoted. Nothing is filed, named, labelled or
garbage-collected that was not going to exist anyway, which is the entire cost objection
to umbrella issues and it does not apply.

The rule: **a follow-up's parent is the issue whose work produced it.** For the nineteen
follow-ups that exist, that is the research issue named in the child's first two lines.

### D2 — Native sub-issues are the record. The comment listing them stops

The set lives in the parent/child relationship and nowhere else. `gh issue view #8` then
answers "what is left from ADR 0005" in one command, with a `n/m` count that cannot go
stale, because it is derived rather than written.

`AGENTS.md` says nothing is stated in full in two places. Today the set is stated in up to
three — the ADR's *Consequences*, a comment on the research issue, and each child's body.
After this:

- **the relationship** is the set. It is the only place the membership is stated.
- **the ADR's *Consequences*** keeps naming the follow-ups, because it states something
  different: *why* each one exists and which D-number it implements. That is the content
  of #52's comment, and it belongs in the ADR, which is the document that owns rationale.
- **the comment on the research issue stops.** It is the copy that went stale within the
  hour on #66, and it is the one with no content of its own.

No theme labels either. A `theme:platform-ui` label would be the same statement a second
time, with no ordering and no progress, and the label set stays as it is.

### D3 — One level deep, one parent, and the parent is whoever opened it

Eight levels are available and one is used. A child of a child makes `n/m` on the
grandparent mean something nobody can read off the screen, and there is no case for it
here: an ADR's follow-ups are siblings.

The single-parent limit is a hard `422`, so the tie-break has to be stated rather than
discovered. **The parent is the issue whose work produced the follow-up** — the one that
decided it should exist. Not the one it depends on, not the one it resembles.

### D4 — What an issue *needs* is a dependency, never a second parent

This is what makes D3's single parent sufficient rather than merely tolerable. Two open
issues already look like they want two parents, and neither actually does:

- **#62**, the update button. Opened by ADR 0005 D5, so its parent is #8. Its body says
  "Depends on the updater from #12 / ADR 0001" — that is a *need*, and it is
  `--blocked-by`, which is many-to-many and shows from both ends.
- **#18**, the Pi configuration and sleep/wake panel. Filed long before ADR 0005, which
  then recorded "**#18 is unblocked.** The Pi configuration and sleep/wake panel was
  waiting on this." It was blocked by #8; it was not opened by it.

So hierarchy answers *whose work is this*, and dependency answers *what does it wait for*.
They are different questions, and the API has a different relation for each. `gh issue
create` takes `--parent`, `--blocked-by` and `--blocking` in the same invocation.

### D5 — The parent is set when the issue is created, not added afterwards

`gh issue create --parent <research issue>`. One flag on a command the procedure already
runs, which is the only reason to believe it will actually happen — there is no second
command to forget, and no state that can drift between filing and linking.

Two places file issues, and both gain the flag:

- `.claude/skills/feature-lifecycle/SKILL.md`, in the clause that already says every
  change an ADR recommends gets its own follow-up issue before the research issue closes.
- `.claude/skills/grooming-an-issue/SKILL.md`, for an issue handed over rather than
  generated: if grooming finds it belongs to an accepted ADR's theme, grooming sets the
  parent, in the same `gh issue edit` that already rewrites the title and body.

A follow-up discovered *during* the work — the #73 case — is filed by the same step, with
the same flag, so it lands under the umbrella without anyone editing a list. That case is
the reason this ADR exists and it needs no special handling.

### D6 — An umbrella stays open until its last child closes, and then it closes

**An umbrella is not allowed to close while any sub-issue is open. When the last one
closes, the umbrella closes.** Both halves are the rule: it may not go early, and it may
not linger.

This reverses what this ADR decided first. The original D6 read *"a closed parent keeps
taking children"*, on the grounds that the API permits it — #66 held an open #70 while
closed and still rendered `0/1` — and that a research issue closes when its ADR merges, so
the umbrella need not be kept open as a container. That is true of the API and it is the
wrong rule. A closed issue is not read. An umbrella whose whole purpose is to answer *what
is left* answers nothing from a closed state, because nobody opens it to ask, and
`gh issue list` does not show it without `--state all`. The `n/m` count is only useful
while someone is looking at it.

So the lifecycle changes for one kind of issue: **a research issue no longer closes when
its ADR merges.** It closes when the work its ADR opened is done. This is a real change to
the Definition of Done, not a clarification of it, and it has a mechanical consequence that
would otherwise bite immediately — the ADR's own pull request must **not** carry
`Closes #<research issue>`, because that is precisely what closes it on merge. #77 was
closed that way, by its own ADR, while holding four open children.

What does not change: **closed children keep counting.** The count is the point. ADR 0004's
set reads `2/4` because #56 and #58 are done and #57 and #59 are not. Parenting only what is
still open would produce `0/2` and lose the denominator, which is the number a maintainer
actually wants.

Neither half of the lifecycle is enforced by GitHub. It does not block closing a parent with
open children — #77 closed at `0/4` — and it does not close a parent when the last child
closes; nothing in the sub-issues documentation offers either, and no setting was found.
D9's audit carries both, and D10 says what that is worth.

### D7 — An issue with no theme stays parentless, and that is not a defect

The failure mode of this decision is inventing umbrellas. Four open issues — #16, #18,
#19 and #77 — descend from no ADR. #16 reviews the pipeline. #19 is a wishlist that maps
to roadmap phases, not to a decision. Giving them a parent would mean minting a theme to
hold them, and a theme that exists only to hold one issue explains nothing.

They stay parentless. `no:parent-issue` is therefore a list to read, not a list to empty,
and D9's audit reports on it accordingly.

### D8 — A research issue becomes an umbrella when its ADR is accepted, not before

#7 and #77 are both open research issues and both will parent a set. Neither gets a child
until its ADR is accepted, because until then the set does not exist — the ADR is what
decides which follow-ups there are. This is the existing rule (no implementation before
the ADR is accepted) and it needs no new sentence, only not to be contradicted.

### D9 — The audit is a script, run on demand, and deliberately not one of the five checks

Prose is not enough for something that must hold — ADR 0003 D5 — and D5's flag is a
convention, not a mechanism: an agent that skips it produces an orphan and nothing
complains.

`scripts/check_issue_umbrellas.py` closes that loop. It is a **heuristic over two windows**,
and the amendment below says what the first version got wrong by calling itself exact:

1. Read `docs/adr/*.md`, take each ADR's number and its `**Issue:** #n` line. That is the
   ADR → research-issue map, offline, from the repository.
2. List issues with `gh issue list --state all --json number,state,title,parent,body,subIssuesSummary`.
   **All** states, not just open: D6's first direction is a *closed* issue with an open child,
   which an open-only listing cannot see.
3. For each, read two windows. The **declaration** is the title plus the first five lines
   after the `## Original request` block, or the first five lines of the body when there is
   no such block; an ADR named there is a lineage claim. **Anywhere** is the title plus the
   whole body. An issue that declares nothing is not judged on its lineage at all. One that
   declares an ADR and has no parent is reported; one whose parent researched no ADR named
   anywhere is reported, unless that parent passes the same test one level up — its own
   parent researched an ADR the parent names. That is the shape ADR 0029, D4 gives a walk:
   a finding goes under the walk issue and names the ADR it is about, not the walk's ADR,
   and is defensible because the walk is defensible under #574. The two windows are deliberately different widths — the narrow one
   decides *whether* the issue claims a lineage, the wide one decides whether its parent is
   defensible.
4. **D6, both directions.** A closed issue with an open sub-issue is reported — it closed
   early. An open issue whose every sub-issue is closed is reported — it is owed a close.
   This is the only place either half of D6 is checked, because GitHub checks neither.
5. **D11.** An issue with sub-issues whose title does not start with U+2602 is reported, and
   so is a title that starts with U+2602 and has no sub-issues.
6. Report the parentless issues with no ADR reference separately, as information — D7 says
   that list is legitimate.

It stays **out of** the five local checks, and out of `checks / check`. Those five run
offline and in seconds; this one needs the network and a token, and a check that fails on
a plane is a check that gets commented out. It is run when a follow-up set is filed and
before a research issue closes.

> **Amended 2026-10-09 under #217.** D9 originally read "It is exact rather than heuristic,
> because the string it needs is already in the first two lines of all nineteen existing
> follow-ups", and step 3 read the first five lines of the body. That was true of the bodies it
> was measured against — an ADR follow-up opens `Implements **D3** of ADR 0003`. It was never
> true of a **groomed** issue, because `grooming-an-issue` reserves the opening for the
> original note, kept verbatim, written before the investigation that establishes which ADR
> the issue is about. Two conventions in this repository, and the window fitted one.
>
> Measured over all 120 issues: 76 name a known ADR somewhere, the five-line window ran the
> lineage check on **39** of them, and the single finding it produced — #100's parent — was
> **wrong**. #100's note names ADR 0004 as provenance and its subject is ADR 0005 D7, whose
> research issue is the parent it already had.
>
> A wider window alone does not fix it. Reading the whole body makes the check run on all 76
> and raises 28 findings, but it also reports #31, #16 and two dozen others whose ADR
> reference is an incidental mention, and it reports **#170** and **#57**, whose parents are
> correct and whose bodies simply never name the parent's ADR. Reading the body after the
> note, with or without the title, adds #57 back as a false positive. Each was measured before
> the two-window rule was chosen; the rule runs on 42 declared follow-ups and reports three,
> none of them #100.
>
> So "exact" was the wrong word twice over: the string is not in every follow-up, and absence
> of a mention is not evidence of a wrong parent. The check is a heuristic, it is named as one
> now, and the error rate above is what it costs. What would reopen it: a convention that puts
> the ADR reference in a field rather than in prose — a label, or a line `grooming-an-issue`
> mandates and `check_instructions.py` asserts — which would make an exact check possible for
> the first time.

This is the weakest decision here, and it is weak for a reason worth naming rather than
hiding: the filing happens through `gh`, which this repository does not wrap, and the only
place the relationship can be read is GitHub. There is no equivalent of the commit guard
available, because there is no local artifact to inspect.

### D10 — What is honest about this, and what gets watched

**It does not survive a bulk import.** Nineteen existing follow-ups get parented by a
one-off follow-up issue. If that is skipped, the tracker is half-migrated and `n/m` lies
by omission on the four sets that predate this.

**The targeted search qualifier does not work.** `parent-issue:#66` returns nothing
through `gh`'s search, in three spellings. Listing a parent's children means
`gh issue view <n>` or the REST endpoint. That is fine for six umbrellas and would not be
fine for sixty.

**Sub-issues are a GitHub feature, and this repository now depends on one more of them.**
The dependency is thin — the data is a pair of issue numbers, and losing it costs the
`n/m` count, not any work — but `AGENTS.md`'s "depend on nothing outside this repository"
is about the Pi's runtime, not about the tracker, and it is worth stating that this is the
boundary being drawn rather than pretending no dependency was added.

**Neither half of D6 has a mechanism behind it.** GitHub does not refuse to close a parent
with open children, and does not close a parent when the last child closes. So the rule the
maintainer asked for is carried by a script that has to be run, and by a procedure that has
to be followed — which is weaker than every other rule in this repository that matters, and
weaker than the rule deserves. The one thing that *is* mechanical is the negative: removing
`Closes #<research issue>` from the ADR's pull request stops the accidental early close,
because that is what caused the only occurrence so far.

**The icon is cosmetic until the audit runs.** D11 makes an umbrella visible in a list, and
nothing puts it there but a person or an agent remembering. A title with no icon and three
children is invisible in exactly the way D11 exists to prevent.

**Watched:** whether the next ADR's follow-ups get their parent at creation without being
reminded, and whether a research issue survives its own ADR's merge. If the first set filed
after this lands orphaned, or the first research issue closes early again, D5's flag and
D6's procedure are not enough and D9's script needs to move somewhere that blocks.

### D11 — The title carries ☂️ from the moment the first child is attached

An umbrella is recognisable in a list without being opened. `gh issue list` prints the
title and nothing about the hierarchy — no count, no child column — so an issue that is a
container looks exactly like one that is a unit of work. The icon is what distinguishes
them at the only place both are seen together.

The form, with the icon **before** the commit-style prefix that `grooming-an-issue`
requires:

```
☂️ Research: how parallel agent sessions stay off each other's branches
```

- It goes on **when the first sub-issue is attached**, in the same step that attaches it —
  not when the issue is filed, because until it has a child it is not an umbrella.
- It **never comes off**. An issue that held a set held it; the icon records that the title
  is a container's title, and stripping it when the last child closes would make the
  finished umbrellas the hardest ones to find.
- A script matches **U+2602 at the start of the title**. The rendered form is
  `☂️` — U+2602 followed by the variation selector U+FE0F — and matching the base
  codepoint alone accepts the title whether or not the selector survived a copy, an editor
  or a terminal.

The icon is a label, not the record: D2 still says the relationship is the only place
membership is stated. A title with the icon and no children is a defect the audit reports,
in the same pass and for the same reason as a child with no parent.

## The current issues, sorted

Fourteen issues are open. This is the mapping D1 produces, verified child-by-child against
each body's own ADR reference — nothing here is inferred from a title.

### Under an accepted ADR's umbrella

| Umbrella | Open children | Closed children | Count becomes | State under D6 |
|---|---|---|---|---|
| **#40** — agent steering, ADR 0003 | — | #42, #43, #44, #45, #46, #47 | 6/6 | stays **closed** — correctly, its set is done |
| **#52** — Pi access, ADR 0004 | #57, #59 | #56, #58 | 2/4 | **reopen** |
| **#8** — platform UI, ADR 0005 | #60, #61, #62, #63, #64 | — | 0/5 | **reopen** |
| **#66** — parallel sessions, ADR 0006 | #70, #71 | #69, #73 | 2/4 | **reopen** |

D6 reaches backwards, and #40 is the case that shows the rule is not merely "umbrellas are
open". Three of the four closed research issues have unfinished sets and are reopened with
the icon; the fourth finished its set and is where it should be. That asymmetry is the rule
working.

Dependencies, which are not parenthood (D4): **#63 blocked-by #60** — rule 4 is reworded
when the UI lands. **#62 blocked-by** the updater from ADR 0001, which has no open
implementation issue; the sort is what surfaced that, and it is a gap in the tracker
rather than something this ADR fixes.

### Parentless, correctly (D7)

| Issue | Why it has no umbrella |
|---|---|
| **#7** | A research issue. Becomes an umbrella when its ADR is accepted (D8). |
| **#77** | The same — and it already is one, holding this ADR's four follow-ups, so under D6 it is **reopened** and retitled with the icon. Parentless is about its own lineage, not its children. |
| **#16** | Reviewing the pipeline. Descends from no decision. |
| **#18** | Pi configuration and sleep/wake panel. ADR 0005 unblocked it (D4) but did not open it, and it needs grooming — it points at `home-utils`, which is deprecated and must not be read. |
| **#19** | A briefing-agent wishlist. Maps to roadmap phases P1–P4, not to an ADR. |

### Not retro-parented

ADR 0001 (#12) and ADR 0002 (#23) filed no follow-up set. #21, #30, #31, #34 and #37 were
opened as ordinary platform work during those phases, not as decisions those ADRs
recommended. Attaching them now would be inventing a lineage to fill a column, and the
`n/m` it produced would mean nothing.

## Consequences

**"What is left from ADR 0005?" becomes one command.** It currently has no answer short of
a full-text search across the tracker, which is the concrete gap #77 identified.

**The number stops being written by hand, so it stops being wrong.** #66's list was stale
inside an hour. A derived count has no stale state.

**Three statements of the same set become one, plus one that says something else.** The
relationship holds membership; the ADR's *Consequences* holds the reasons. The comment on
the research issue goes away.

**Two skills gain a flag, and neither gains a step.** `--parent` rides on a `gh issue
create` that is already there. The Definition of Done does not get longer, which matters
for something that has to happen on every follow-up forever.

**One script arrives that needs the network**, the first in this repository that does. It
is kept out of the five checks for exactly that reason, and that is a compromise rather
than a win.

**A one-off migration is owed.** Nineteen issues across four sets need their parent set,
and until that runs the tracker is inconsistent in a way that is worse than having no
umbrellas at all.

**A research issue now outlives its ADR**, which is the first time the Definition of Done
has had a step that is not reached on the day the work merges. Three closed issues reopen,
and the habit of writing `Closes #<n>` into an ADR's pull request has to stop for that one
kind of issue.

**Four follow-up issues**, in dependency order: **#82** the retroactive parenting of the
four existing sets, which is what makes every other piece observable; **#83** the
`--parent` flag written into `feature-lifecycle` and `grooming-an-issue`, and the comment
convention removed (D2, D5, D8); **#84** `scripts/check_issue_umbrellas.py` and its tests
(D9), blocked by #82 so that it is not run against a half-migrated tracker; **#85** the D4
dependencies that are true today — #63 blocked-by #60 — and the updater implementation
issue that #62 waits on and that ADR 0001 never filed.

All four were filed with `--parent 77`, which is D5 applied to this ADR's own follow-ups
rather than described. #77 is therefore the first umbrella in the repository, and it reads
`0/4` before any of them is worked — reopened and retitled `☂️ Research: …` under D6 and D11,
having been closed by its own pull request on the day it was accepted.

## Alternatives considered

**A new umbrella issue per theme**, as #77 literally describes. Rejected in D1: the
umbrella already exists as the research issue, and minting a second issue to track the
first one's children means two titles for one theme, a decision about which of them the
children reference, and a new artifact that can be forgotten. **Reopened by** a theme that
no ADR produced growing past two or three issues — at which point there is a real grouping
with no home, and the cheapest home is an issue.

**A task-list checklist in the research issue body** — `- [ ] #70`. Rejected: this is what
#52's and #66's comments already are in spirit, and it is the artifact that went stale. It
is hand-maintained, it has no reverse link on the child, and a closed issue in the list
looks identical to an open one until each is opened. **Reopened by** nothing; native
sub-issues render the same information and derive it.

**Labels, one per theme.** Rejected in D2: many-to-many, which sounds like an advantage
until D4 shows the many-to-many case is a dependency and not a theme. No ordering, no
progress, no parent to read the set off, and `AGENTS.md` forbids the second statement of
the same fact. **Reopened by** needing a grouping that genuinely crosses ADRs — a "touches
the send gate" cross-cut, say, which is an attribute of an issue and not its lineage.

**Milestones.** Rejected: none exist on this repository today, an issue can be in exactly
one, and a milestone is a shipping date with a burn-down. The themes here are not dated —
ADR 0004's set has been open for hours and ADR 0003's is complete — and closing a milestone
does something to its issues that closing a research issue does not. **Reopened by** the
roadmap's P-phases needing dates, which is what milestones are actually for and is a
different question from this one.

**GitHub Projects.** Rejected: it needs a token scope this checkout does not hold —
`gh project list` fails with `missing required scopes [read:project]` — so every agent
session would need a broader token than it needs today, to read a board that one
maintainer with fourteen open issues does not need. The board also lives outside the
repository, so the grouping would stop being derivable from a clone plus the tracker.
**Reopened by** more than one person working the tracker, where a board's views earn the
scope.

**Issue types** (`gh issue create --type`). Rejected: not a grouping at all — it
classifies an issue as bug/feature/task, which the labels already do here, and the
endpoint is organisation-scoped (`/orgs/MichaelWeinhold/issue-types` returns `404` for
this user account). **Reopened by** nothing; it answers a different question.

**Deeper nesting**, a sub-issue under a sub-issue. Rejected in D3: it makes the parent's
`n/m` unreadable and the sets here are flat. **Reopened by** an ADR whose follow-ups are
themselves large enough to be decomposed, which has not happened in six.

**Parenting by dependency rather than by origin** — making #62 a child of the updater work
it waits on. Rejected in D4: the single-parent limit forces one answer, and "who opened
this" is stable and knowable from the child's own first line, while "what does it need"
changes as work lands and is genuinely many-valued. **Reopened by** nothing; the
dependency relation covers the other reading.

**Putting the audit in `checks / check`.** Rejected in D9: it needs the network and a
token, while the other five checks are offline and fast, and a merge gate that fails
without connectivity gets bypassed rather than fixed. **Reopened by** the audit finding a
real orphan more than once — a rule that is broken repeatedly has to move to where it
blocks.

**A hook on `gh issue create`.** Rejected: the guard would have to refuse a filing with no
`--parent`, and D7 says a parentless issue is legitimate, so the hook cannot tell a correct
filing from a forgotten one. It would block the four issues that should stay parentless and
pass an orphan whose parent is wrong. **Reopened by** a future where every issue does
belong to a theme, which the roadmap gives no reason to expect.

**A closed umbrella that keeps taking children** — this ADR's own first answer, rejected in
the amended D6. The API allows it and it costs nothing to implement, which is what made it
attractive: a research issue closes when its ADR merges, as it always has, and the count goes
on accruing behind it. Rejected because a closed issue is not read, and `gh issue list` hides
it without `--state all`, so the count that is the whole point of D2 is rendered where nobody
looks. **Reopened by** GitHub surfacing a closed parent's progress somewhere a maintainer
actually passes — a dashboard, a default listing — at which point keeping an issue open for
visibility is a cost with no benefit.

**Stripping the icon when the last child closes**, so that ☂️ means "has open work".
Rejected in D11: it makes the completed umbrellas the hardest to find, and the question "what
did ADR 0003 open?" is asked about finished sets more often than unfinished ones. **Reopened
by** the icon becoming noise, which needs more umbrellas than this repository will have.

**An issue type or a label instead of an icon in the title.** Rejected: both were already
rejected in D2 and the *Alternatives* above for carrying the theme, and neither shows up in
`gh issue list`'s title column, which is the one place D11 needs to be visible. A label does
appear in that output, but as one of several in a labels column rather than at the front of
the title, and `AGENTS.md` forbids the second statement of a fact the relationship already
holds. **Reopened by** an organisation account making issue types available, where the type is
rendered distinctly and is not a second statement of anything.

**Doing nothing, and writing the set into each ADR's *Consequences*.** This is the honest
minimum, and it is what ADR 0006 already does. Rejected because it is one-directional:
the ADR names the children, so the children are findable from the ADR, but the *state* is
not — there is no count, and a follow-up filed after the ADR merged (#73, the case in the
Context) is not in it. Prose written once cannot track something that changes. **Reopened
by** the sub-issue relation being lost or deprecated by GitHub, at which point the ADR text
is the fallback and is still there, because D2 keeps it.
