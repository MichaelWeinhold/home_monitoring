# 9. Three more rules become mechanisms, each duplicated fact gets one statement, and the length check becomes a gauge

- **Status:** Accepted
- **Date:** 2026-10-07, accepted 2026-10-08
- **Issue:** #193
- **Supersedes:** nothing. **Amends ADR 0003 D5**, whose table of mechanisms gains three
  rows, and **ADR 0003 D9**, whose length signal becomes a gauge over a combined budget.
  It also amends `.claude/rules/pipeline.md`'s "Adding a check means editing `checks.yml`",
  which was true while every check was offline.
- **Amended:** 2026-10-09 under #227. **D6's combined ceiling is `270`**, measured after the
  trim rather than predicted here. The note below D6 is the arithmetic.

## Context

#193 asks whether anything in the steering set could become a deterministic script or a
skill, and whether there is duplication to remove. Reading it to scope the work turned up a
third thing neither half names, and it is the one that constrains the other two: **the root
file is full.**

### The set under review, and what each part costs

| Part | Lines | Loaded |
|---|---|---|
| `AGENTS.md` | 200 | every turn |
| `CLAUDE.md` | 83 | every turn |
| `.claude/rules/*.md` (4) | 268 | only on a `paths:` match |
| `.claude/skills/*/SKILL.md` (4) | 611 | description at startup, body on invocation |
| `.claude/hooks/git_commit_guard.py` | 275 | before every `Bash` call |
| `.claude/settings.json` | — | startup |

ADR 0003 built this shape and it has held. All four `paths:` globs match tracked files — 8,
4, 6, 9 and 30 of them — and all four skill `name:` fields match their directories, so the
silent-absence failure ADR 0003 named as the price of the split has not happened. There is
no `.claude/agents/`, which is ADR 0003 D6 still holding, and neither of D6's reopen
conditions has occurred.

### The root file is full

`scripts/check_instructions.py` fails above `LIMIT = 200`. `AGENTS.md` is **200 lines** and
the check passes. There is no headroom at all: the next invariant has to displace an
existing one.

The defect is not the ceiling, which ADR 0003 D2 argued for and this ADR keeps. It is that
**nothing says how close the file is until it is over.** A passing run prints nothing, so
200/200 and 120/200 look identical, and the wall is discovered by the change that hits it.

Always-on is `AGENTS.md` plus `CLAUDE.md` plus any unscoped rule: **283 lines today**. The
limit is per file, so a 200-line file split in two satisfies it at 400 lines. The quantity
D9 signal 1 cares about is the sum, and nothing measures the sum.

### Four facts are stated two to four times, and one has already drifted

`AGENTS.md`, *Where a new rule goes*, states the standard: "Nothing is stated in full in two
places; the second place gets a pointer." Measured against itself:

| Fact | Stated in full in |
|---|---|
| The five local checks, as a command list | `AGENTS.md:107-111`, `feature-lifecycle:63-67`, `rules/pipeline.md:13-17`, `checks.yml:30-42` |
| The branch ruleset's terms | `AGENTS.md:130-132`, `promoting-to-production:58-60` |
| `main` squash/rebase, `production` merge-commit | `AGENTS.md:133-134`, `feature-lifecycle:216`, `promoting-to-production:54-58` |
| The prompt audit: `/doctor` argument, v2.1.283 floor, exits 0/3/1 | `CLAUDE.md:51-60`, `promoting-to-production:30-50`, `rules/pipeline.md:91-97`, `docs/MANUAL_STEPS.md:1205` |

**The first has already drifted.** Three copies say `uv run pytest`; `checks.yml:39` says
`uv run pytest -q`. It is harmless, which is the point — nothing would have caught a copy
that mattered, and a sixth check is four edits.

The fourth is the sharpest: `CLAUDE.md:51` opens with "as
`.claude/skills/promoting-to-production/SKILL.md` says" and then restates the exit codes and
the version floor anyway.

Only two sentences in the whole set are byte-identical across files. So this is restatement
in different words, which is the kind that drifts without looking wrong.

### What `CLAUDE.md` is carrying

ADR 0003 D7 put rationale in `README.md` and the ADRs, invariants in the agent file. Of
`CLAUDE.md`'s 83 always-on lines, four sections of nineteen:

- `13-26` *What Claude Code loads on its own* — genuinely client-specific.
- `27-45` *Working beside another session* — worktree procedure that `feature-lifecycle`
  step 2 already owns.
- `46-64` *Three checks that are not in CI* — one of the three restates the prompt audit.
- `65-83` *Attribution* — the narrative of #76: what the wrong types did, and that
  `claude doctor` had been reporting it the whole time. Rationale.

`AGENTS.md` carries rationale too, in the same way: the `.claude/settings.local.json`
paragraph is Claude-client behaviour in the agent-neutral file, and the send-gate and
secrets passages argue rather than instruct.

### What the history says about each candidate

ADR 0003 D5 and `rules/pipeline.md:88-89` both state the test: "A rule that is violated and
matters becomes a hook or a setting, never a better sentence." Four rules pass it and are
still prose. Each was measured against what this repository has actually done.

**The branch name.** `feature-lifecycle:38-43` tells a worktree session to rename
`worktree-chore+adr-x` to `chore/adr-x`, then admits "Nothing breaks loudly if it is skipped
— the ruleset and the commit guard both accept the client's name." Of 85 distinct merged
head branches, **80 conform** to `feat/`, `fix/` or `chore/`. The five that do not are
decisive about *where* the check belongs: three are `dependabot/uv/*`, one is `main` from a
promotion PR, and one is `claude/eloquent-sagan-1t14cx` from before the convention. None of
the five is produced by a local commit in an agent session, and all three kinds would redden
a CI job that graded branch names.

**A PR's closing references.** `feature-lifecycle:159-188` spends thirty lines on GitHub's
closing keywords and then asks for a manual readback. Over the last **100 merged pull
requests there is exactly one violation**: PR 81, prefix `#77`, closed `#62` as well — the
#87 incident. One in a hundred, and invisible afterwards, because an accidental close leaves
no commit and no comment.

The second half of that rule — an ADR's PR must not close its research issue — has **no
violation since ADR 0007 made it**: PR 88 and PR 188 both closed nothing. The six ADR pull
requests that did close their research issue all predate the rule or are PR 81 itself, which
is the one that created it.

**`.claude/settings.json` key types.** #76: `attribution.commit` and `attribution.pr` are
strings and were set to `false`, so the client discarded both and went on offering the
trailer. `CLAUDE.md:61-63` names `claude doctor` as the only thing that sees it, and lists
it among the checks that are not in CI.

**Glob and frontmatter liveness.** Nothing enforces what is true today.

### The fifth candidate is already a script, and it is 45% accurate

`scripts/check_issue_umbrellas.py` is 238 lines with tests, and **no instruction file
mentions it**: `grep -rln check_issue_umbrellas AGENTS.md CLAUDE.md .claude/` returns
nothing. ADR 0007 D9 decided when it runs; the sentence never left the ADR.

Its first recorded run, during #193's grooming, reported one problem, and the problem was
its own. It reads five body lines, and `grooming-an-issue` fills those with the verbatim
original request, so the lineage check sees 29 of the 64 issues that name an ADR and called
#100's correct parent wrong. That is **#217**, and this ADR sequences behind it rather than
restating it.

## Decision

### D1 — Branch-name conformance joins the commit guard, and stays out of CI

`.claude/hooks/git_commit_guard.py` refuses a commit when `HEAD` is on a branch that is not
`main` or `production` and does not match `feat/`, `fix/` or `chore/` followed by a
shortname. The guard already resolves the current branch to refuse the protected two; this
is the same read and the same exit code.

**It is a hook and not a check, on the evidence above.** The three `dependabot/uv/*`
branches and the `main` head of a promotion PR are legitimate and non-conforming, and none
of them reaches a hook that only runs inside an agent session. A CI job grading branch names
would redden every dependency bump and every promotion.

**A detached `HEAD` is not refused.** `current_branch` returns nothing during a rebase, and
a conflict resolution mid-rebase is a legitimate commit. The intent check already covers the
case this one would otherwise catch there.

This is the rule `feature-lifecycle:38-43` says out loud is unenforced, so the same change
deletes that admission and the sentence explaining why it had to be written down.

### D2 — `check_instructions.py` gains three offline assertions

It already parses the always-on set, runs in the five checks and needs no network. Three
things join it, all exactly decidable:

1. **The settings values this repository depends on.** `includeGitInstructions` is `false`,
   `attribution.commit` and `attribution.pr` are `""`, `attribution.sessionUrl` is `false`.
   Exact values, not types: `""` is what "off" means for a string key, and asserting the
   type alone is what #76 would have passed.
2. **The command lists agree.** The `## Tooling` block in `AGENTS.md` and the `run:` steps
   of `checks.yml` must be identical, in order. `-q` comes off `pytest` in the workflow so
   the comparison can be equality — a prefix comparison would accept
   `pytest --ignore=…` and that is the loophole worth not opening.
3. **Globs and frontmatter are live.** Every `paths:` glob in a scoped rule matches at least
   one tracked file; every `SKILL.md` has a `name:` equal to its directory and a non-empty
   `description:`.

**Assertion 1 does not replace `claude doctor`.** It covers the four keys this repository
relies on, not the file's validity, so `claude doctor` stays in `CLAUDE.md` for the key
nobody has thought of yet. What it removes is the #76 regression specifically, and
`CLAUDE.md`'s list of three becomes a list of two.

A client release that changed one of those four key types would redden this check. That is
the correct signal and not a false one: the settings would then have to be rewritten, and
the check naming the key is how anybody finds out.

### D3 — A PR's closing references are a gate, in a workflow of their own

A new `.github/workflows/pr-closes.yml`, triggered on `pull_request` with
`types: [opened, edited, synchronize, reopened]`, asserts two things about the PR:

- **The closing set is a subset of the issue in the commit prefix.** Subset, not equality:
  `Part of #190` legitimately closes nothing, and PR 214 is a live example of a PR that
  closes nothing on purpose.
- **If that prefix issue is a research issue, the closing set is empty.** Research issues
  are derivable offline from the `**Issue:** #n` headers in `docs/adr/*.md`, which is the map
  `scripts/check_issue_umbrellas.py` already builds. The gate imports `research_issues()`
  rather than building a second copy.

**It is a separate workflow file, not a sixth step in `checks.yml`.** `checks.yml` is called
by `main.yml` and `production.yml` as well, where a PR body does not exist, and it needs
`edited` in its trigger — which on `pr.yml` would re-run all five checks on every body edit.
`rules/pipeline.md`'s "Adding a check means editing `checks.yml`" is amended to cover the
five mandatory offline checks, which is what it was written about; a PR-context gate is a
different thing, and `pipeline.md` says so in the same change.

**Making it required is a ruleset edit**, which is manual and belongs in
`docs/MANUAL_STEPS.md` with the other two. Until the ruleset names it, a failure is a
visible red and not a block, and the follow-up says which of the two states it is in rather
than leaving it ambiguous.

**Unverified, and flagged rather than assumed:** that `closingIssuesReferences` is readable
with a `pull-requests: read` token. It is a GraphQL field and the permission is the
documented one, but no run in this repository has proved it. The follow-up confirms it on a
real PR before the gate is called done, and if the token is insufficient the fallback is a
step the agent runs, which is weaker and would be recorded as such.

### D4 — The five checks are stated twice, and the two statements are compared

Four copies become two, and both are load-bearing:

- **`AGENTS.md:107-111`** keeps the full list. The classification table sends commands here,
  and a command list an agent can read without opening a YAML file is worth its five lines.
- **`checks.yml`** keeps the steps, because the runner needs them.

`feature-lifecycle:63-67` and `rules/pipeline.md:13-17` become pointers. D2's second
assertion is what keeps the two remaining copies equal, so this is not two statements kept
in step by discipline.

### D5 — Each duplicated fact gets one full statement, chosen by the classification table

| Fact | Full statement | Pointers |
|---|---|---|
| The five checks | `AGENTS.md` — commands | `feature-lifecycle`, `rules/pipeline.md` |
| The ruleset's terms | `AGENTS.md` — invariant | `promoting-to-production` |
| Squash on `main`, merge commit on `production` | `AGENTS.md` — invariant | `feature-lifecycle`, `promoting-to-production` |
| The prompt audit | `promoting-to-production` — procedure | `CLAUDE.md`, `rules/pipeline.md`, `docs/MANUAL_STEPS.md` |

A skill keeps the **command** it runs even where the policy lives in `AGENTS.md`:
`gh pr merge <n> --squash` is a step, not a restatement of which merge types are enabled.

The prompt audit goes the other way from the rest, and deliberately. It is a procedure step,
so the skill owns it in full — including the `/doctor`-argument fact, which another agent
needs as much as this client does. `CLAUDE.md` keeps a pointer and nothing else.

### D6 — The ceiling does not rise, the check becomes a gauge, and the budget is combined

Three parts:

1. **`LIMIT` stays 200 per always-on file.** It came from Anthropic's documented target by
   way of ADR 0003 D2. Raising a limit because the file reached it is how the old
   `CLAUDE.md` got to 303.
2. **The check prints headroom on success** — `AGENTS.md 200/200 (0 lines of headroom)` —
   for every always-on file, on every local run and in every CI log. A gauge costs two lines
   and turns a wall discovered into a number watched. This is the actual fix for the finding;
   zero headroom is intended friction, and being unable to see it is not.
3. **A combined always-on ceiling joins it**, over `AGENTS.md` plus `CLAUDE.md` plus any
   unscoped rule, because a per-file limit is satisfied by splitting a file and the sum is
   what D9 signal 1 is about.

**The combined number is set by the follow-up that trims, not here.** It is today's 283
minus what D5 and the rationale move take out, rounded up to the next ten.
`rules/pipeline.md` already states the ordering this follows — "fix first, then check, never
the reverse" — and a ceiling set before the trim would either be slack enough to permit the
regrowth it exists to catch, or red on arrival.

> **Set on 2026-10-09 under #227: `COMBINED_LIMIT = 270`.** 283 at the time this ADR was
> written; D5 took `CLAUDE.md` from 81 to 76 under #226; the rationale move took `AGENTS.md`
> from 200 to 194 and `CLAUDE.md` from 76 to 71. Measured total **265**, so the next ten is
> 270 and the set keeps 5 lines of slack.
>
> The four passages D6's follow-up named account for only 2 of `AGENTS.md`'s 6 lines. The
> other 4 came from applying ADR 0003 D7 to passages nobody had enumerated — the *What this
> is* paragraph that README's intro already carries, the `disallow_any_explicit` reason, the
> rationale clause on architecture rule numbering, and the "not path-scoped, on purpose"
> sentence that *Where a new rule goes* states one section earlier. Stopping at the four
> would have left the combined total at 269 against a ceiling of 270, which is the "red on
> arrival" this paragraph warns about, reached by arithmetic rather than by choice.

### D7 — What stays prose, and is labelled as prose

- **The architecture rules.** "Import ports, never adapters" is a judgement, and a hook
  approximating it would block correct work. Unchanged from ADR 0003's rejection of moving
  everything into hooks.
- **A new config key in `config.example.toml` or `.env.example` in the same commit.** ADR
  0003 D5 called this the weakest candidate in its set and deferred it; it still is.
  Deciding whether a staged diff adds a settings field means reading pydantic models, and a
  guess either nags or misses. **Reopened by** a settings layer where the key set is
  enumerable from one module.
- **A commit-message check in CI.** ADR 0003 D5 rejected it because the history predates the
  convention. The commit guard already refuses a malformed message locally, so the gap is
  commits made outside an agent session, and nothing in the record shows one.
- **Adherence.** ADR 0003 D9 refuses to claim it and nothing here changes that. Every
  decision above is a mechanism or a line count, both of which are observable.

### D8 — The follow-ups, and the order they land in

Filed under #193, which becomes an umbrella when the first is attached:

1. **D1** — the commit guard refuses a non-conforming branch name, with a reproduction test.
2. **D2** — `check_instructions.py` gains the three assertions, and `checks.yml` loses `-q`.
   One issue, because all three touch one file and peers are landing changes beside it.
3. **D3** — `pr-closes.yml`, the `pipeline.md` amendment, and the ruleset manual step.
4. **D5** — the four facts collapse to one statement each.
5. **D6** — the gauge, the combined ceiling, and the rationale moved out of `AGENTS.md` and
   `CLAUDE.md`. **After 4**, which is where part of the headroom comes from.
6. **ADR 0007 D9's trigger** — the umbrella audit's two moments written into
   `feature-lifecycle` and `grooming-an-issue`. **Blocked by #217**: a trigger pointing at a
   45%-accurate check is worth writing once.

2 and 4 both edit `AGENTS.md`; 2 touches five command lines and 4 touches the pointers, so
either order works and whichever lands second rebases.

## Consequences

**Three rules stop depending on being read.** A branch named by the client, a settings key
with the wrong type, and a PR closing somebody else's issue each become a refusal or a red
job instead of a sentence somebody has to have read.

**The guard can now refuse a commit for a reason the user did not cause.** A branch cut by
the client is the normal case, and the first commit in a fresh worktree is where the refusal
will land. The message has to name the rename command, or the mechanism is just an obstacle.

**The five checks become six commands locally and stay five in CI.** `check_instructions.py`
is one of the five and now also asserts things about `checks.yml` and `.claude/settings.json`
— so a workflow edit can fail the instruction check, which reads oddly until the failure
message says which file disagrees with which.

**One more workflow file.** `rules/pipeline.md`'s "One file, three entry points" gains a
fourth that is not an entry point, and the rule it taught — add a check to `checks.yml`, not
to one caller — now needs the offline/PR-context distinction spelled out or it will be
mis-applied.

**`CLAUDE.md` gets smaller and more Claude-specific.** It keeps the loading table and two
manual checks; the worktree procedure joins the skill that owns step 2 and the #76 narrative
joins ADR 0003, where the decision it narrates lives.

**The always-on budget becomes a number somebody can watch**, and the first thing it will
show is that there is no room. That is the intended reading.

**Nothing here claims the rules are followed more often.** It claims three failures become
impossible and one quantity becomes visible.

## Alternatives considered

**One script that runs all five checks, which the prose copies point at.** The shape #193
proposed for D4. Rejected: `checks.yml` loses per-step naming, so a red pipeline stops
saying which check failed without opening the log, and the indirection buys nothing a
comparison does not. The comparison gets the same guarantee and keeps the list where an
agent reads it. **Reopened by** the local and CI command sets needing to diverge for a real
reason, at which point equality is the wrong assertion and a script is the better one.

**A branch-name check in CI instead of the hook.** Stronger in principle — it cannot be
skipped by an agent that never loads the hook. Rejected on the measurement: three dependabot
branches, the `main` head of every promotion, and one pre-convention branch would all redden
it. **Reopened by** a way to scope such a job to branches an agent cut, which GitHub does not
offer today.

**The closing-reference check as a script the agent runs at step 5.** Simpler, no workflow
file, no token question. Rejected because #217 is the standing demonstration of what a
gh-dependent script nobody is told to run is worth, and because this rule's whole problem is
that its violation is invisible — a gate that runs without being invoked is the point.
**Reopened by** `pull-requests: read` turning out to be insufficient for
`closingIssuesReferences`, which D3 flags as unverified.

**Raise `LIMIT` to 250.** Honest about the file being full and costs nothing today.
Rejected: the number came from the documented target and the file is full of content D5 and
D7 can move, so raising it would spend the budget before trying the cheaper fix. **Reopened
by** a trimmed `AGENTS.md` that is still at the ceiling with nothing left that classifies
elsewhere.

**Drop the per-file limit and keep only the combined one.** Cleaner, one number. Rejected:
the per-file limit is also the thing that keeps `CLAUDE.md` from absorbing `AGENTS.md`
content to dodge a sum, and two cheap checks are better than one clever one.

**Fold the ADR-exception half of D3 into prose and gate only the subset rule.** The subset
rule has one historical violation and the ADR half has none since the rule existed, so
gating only the first is defensible. Rejected because the research-issue map is already
built by `check_issue_umbrellas.py` and reusing it costs about five lines, which is less than
the paragraph of prose it replaces. **Reopened by** the map becoming expensive to derive.

**Make #193's dedup create the headroom for a sixth architecture rule, and stop there.**
Rejected: D5 removes lines from the skills and the rules, which are not always-on, and from
`AGENTS.md` it removes almost nothing. The headroom has to come from rationale leaving the
always-on files, which is D6 and is a different change — recorded here because the two look
interchangeable and are not.
