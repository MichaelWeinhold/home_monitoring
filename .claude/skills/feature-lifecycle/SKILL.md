---
name: feature-lifecycle
description: The Definition of Done for this repository — issue, feature branch, five local checks, single-line prefixed commit, PR, green pipeline, squash merge. Use before starting any feature, fix or chore, before every commit, and before reporting any work finished.
---

# Working a change from issue to merge

A change is **done** only when every step below has happened, **in this order**.
Missing one means the change is still in progress: do not report it as finished
and do not hand it over.

## 1. There is an issue, and it has been groomed

Every change starts from one.

- An issue number was handed over → groom it first with the `grooming-an-issue`
  skill, report the grooming back, then follow it.
- A description was handed over → open the issue first with `gh issue create`,
  written in the shape `grooming-an-issue` gives — the description verbatim as
  the original request — report it back, then follow it. A description of
  something behaving wrongly opens as `gh issue create --label bug`, titled
  `Fix:` — the label is what step 3 below reads. `grooming-an-issue` has which `Fix:` is a bug and which is not.

Cut no branch before the issue exists and reads correctly.

## 2. It is on its own feature branch, cut from `main`

**Find out who else is in this checkout, before the branch.** The first session
in a checkout keeps it; a session that finds another already there works in its
own worktree instead. Another agent uses `git worktree add` and
`git worktree remove`; in Claude Code the moves are these:

| Mechanism | What it does |
|---|---|
| `ListAgents` | lists the peer sessions; it reports a moment, so re-read it |
| `claude --worktree <name>` | launches into a worktree, branched from `origin/main` |
| `EnterWorktree` / `ExitWorktree` | the same mid-session, and the way back out |
| `.claude/worktrees/` | where both of them land, one directory per worktree |
| `SendMessage` | reaches a peer session, for the repair in step 4 |

In the shared checkout — a worktree skips this block, since its branch already
exists, cut from `origin/main`, and `git checkout main` is refused there while
the shared checkout has `main`:

```bash
git checkout main && git pull
git checkout -b <type>/<shortname>
```

`feat/<shortname>` for a capability, `fix/<shortname>` for a bug,
`chore/<shortname>` for the rest. **A worktree's branch is not named what you
asked for, and renaming it is yours to do**: the client cuts
`worktree-chore+adr-x` where this requires `chore/adr-x`, so run
`git branch -m <type>/<shortname>` inside the worktree before the first commit.

Verify the branch before the first edit — `.claude/hooks/git_commit_guard.py`
refuses a commit on `main` or `production`, on a branch whose name is none of
those three, and on a branch this session did not switch to, but it cannot undo
work already made in the wrong place.

**Staying in a shared checkout costs a reading discipline instead.** A content
read names a revision — `git show <ref>:<path>`, `git diff <refA>..<refB>`,
`git ls-tree <ref>` — because none of those can be falsified by a peer's
`checkout`, `rebase` or step 7's own `git pull`, while `cat`, `grep -r` and
`git log` with no revision answer for whatever branch the tree is on at that
instant. A live-state read — `git status`, `git branch --show-current`,
`git worktree list`, `ListAgents`, anything about the Pi — has no revision to
name and no fix: it is a timestamped observation, re-read where it is used and
never carried across a turn. → ADR 0006, D1 and D10.

## 3. All five checks pass locally, with no errors

The five commands are the `## Tooling` block in `AGENTS.md`, which is loaded on
every turn — run them from there rather than from a copy here, and
`scripts/check_instructions.py` asserts that CI runs the same five.

No errors from `ruff check`, no diff from `ruff format --check`, clean under
`mypy` strict, green from `pytest`, and in shape from `check_instructions.py`.
This step exists so that step 6 is a confirmation rather than a discovery. Do not
use CI as the first place the checks run.

### On a `bug`, pytest runs twice

A fix for an issue labelled `bug` starts with a test that fails **because of the
bug** — written against the unfixed code and watched failing, before a line of
the fix exists:

```bash
uv run pytest tests/test_<thing>.py -k <name>   # red, and red for the bug's reason
#   … then the fix …
uv run pytest                                   # green, and nothing else moved
```

The order is the point, not the test. A test written after the fix agrees with
whatever the fix happened to do; a test watched failing first proves that the bug
is the thing that got fixed. Read the red output before continuing — a test that
fails on a typo or a missing import reproduces nothing.

Both land in **one** commit. Step 4 commits only with the five checks green, so a
committed red test would redden the pull request on purpose. "First" is the order
they are written in, not two commits.

**Where it does not apply.** This is a judgement to make out loud, not a silence:

- The subject is a document, a comment or a message. Nothing misbehaved, so there
  is nothing to assert — and such an issue carries `documentation` rather than
  `bug`, so it never reaches this subsection.
- Reproducing it would need production data, a paid provider or the real Telegram
  account. `AGENTS.md` forbids all three outright, and that rule wins.
- It happens only on the Pi. Look for the part that is testable here before
  accepting this one: issue 107 and issue 114 were both Pi outages, and both fixes
  are covered by `tests/test_install_script.py`, because `install.sh` is a file
  this laptop can read. Only when nothing is left does the check belong in
  `scripts/pi_preflight.py` or `docs/MANUAL_STEPS.md` instead.

Name which of these applied in the PR body. A fix with no test and no sentence
about it reads as an oversight, and afterwards nobody can tell the two apart.

## 4. It is committed

Commit as soon as a **meaningful partial implementation** stands — not once at
the end.

- **One line.** No description, no body prose, no second `-m`.
- **Prefixed with the issue number**: `Feat(#<n>): …` for a capability,
  `Fix(#<n>): …` for a bug, `Chore(#<n>): …` for the rest. Example:
  `Fix(#12): drop Telegram updates from unknown chat IDs`.
- Only an incidental one-off — a typo, a formatting fix — may be a plain
  one-liner with no prefix.
- **The author is the human.** No `Co-Authored-By: Claude`, no "generated with"
  footer, no `Claude-Session:` line, no link to the session. The message is the
  subject line and nothing else.

The last two are held by `.claude/settings.json` and the commit hook, so a
malformed message is refused rather than committed. A refusal prints its reason:
fix the message, never work around the hook.

Push after each commit:

```bash
git push -u origin <branch>
```

### If the commit landed on a peer's branch

A peer cutting a branch between your `git checkout -b` and your `git commit`
puts the commit on their branch, and verifying the branch beforehand does not
prevent it. Repair it at the ref level, so the peer's `HEAD` and working tree
never move:

```bash
git branch -f <your-branch> <sha>   # the commit, onto the branch it belongs on
git push -u origin <your-branch>
git reset --soft <peer-tip>         # the peer's branch, back where they left it
git restore --staged .
```

Then tell the peer — in Claude Code, `SendMessage`. What is **not** the recipe:
`git reset --hard`, a checkout of the peer's branch, or a force-push of anything
that is not your own branch. → ADR 0006, D6.

## 5. A PR is open

```bash
gh pr create
```

Reference the issue so the merge closes it. **The only issue a pull request may
close is its own** — the number in the branch's commit prefix, never a second
one, and never a different one. Write `Part of #<n>` when the merge advances an
issue without finishing it. The PR description carries no attribution footer
either.

**Every other number in the body is written so GitHub cannot read it as a
directive.** GitHub parses `close`, `closes`, `closed`, `fix`, `fixes`, `fixed`,
`resolve`, `resolves` and `resolved` in front of an issue reference, with or
without a colon between them, anywhere in the body. It is not reading the
sentence: one that puts a number *out* of scope closes it exactly as readily as
one that says the work is done — `not this ADR's to fix: #62` is what closed
issue 62 on pull request 81. Write `issue 62`, or move the number away from the
keyword.

Then read back what GitHub derived, rather than trusting the prose that produced
it:

```bash
gh pr view <n> --json closingIssuesReferences
```

Worth the second it costs, because this one is invisible afterwards: an
accidental close carries no commit and no comment, so it is indistinguishable
from a deliberate one. → #87.

**The narrow case where the count is zero on purpose: an ADR's pull request must
not close its research issue.** A research issue is an umbrella — it holds the
follow-ups its ADR recommends, and it closes when the last of them closes, not
on merge day. So `answers issue 77`, never `Closes #77`.

`pr-closes.yml` asserts both of those on every PR, re-runs when the body is
edited, and the ruleset requires its `closing-references` check before a merge.
Still read the references back yourself: the gate reports only after a runner
has started, and the readback is the second it costs to know now rather than
then. → ADR 0009, D3.

## 6. The pipeline has finished and is green

```bash
gh pr checks <n> --watch
```

A pipeline still running is not done. On failure:

```bash
gh run view <id> --log
```

Fix, commit, push, and wait again until green. If the PR is not mergeable
because the branch is behind, fetch, rebase onto `origin/main` and force-push.
A worktree's local `main` is not updated by anything here, so rebasing onto it
can leave the branch exactly as far behind. The ruleset protects `main` and
`production`, never a feature branch:

```bash
git fetch origin && git rebase origin/main && git push --force-with-lease
```

## 7. It is merged

```bash
gh pr merge <n> --squash --delete-branch
```

Once step 6 is green and only then. The merge types each branch enables are in
`AGENTS.md`, *How work happens here*. There is no human review gate on this
repo: green means merge, not green means fix it. Never merge a PR whose pipeline
has not finished, and never bypass the ruleset.

The merge is not always the last close. If the issue has a parent, read the
parent's count — `gh issue view <parent>` at `n/n` means this was the last open
child and the parent closes now. GitHub does not close it for you, and
`scripts/check_issue_umbrellas.py` is run before that close — *A research issue
is different* below has what it reports and what its exit codes mean.

### If the work was done in a worktree

**Leave the worktree before merging, and merge from the main checkout.** In this
order nothing has to be confirmed and nothing is left behind:

1. `ExitWorktree` with **`keep`** — back in the main checkout, and the lock the
   client holds on its own worktree is released.
2. `gh pr merge <n> --squash --delete-branch`, run **from the main checkout**. It
   merges, deletes the remote and the local branch, and removes the worktree. The
   shared checkout's `HEAD`, current branch and working tree are untouched, so
   this is safe while another session is in it.
3. `rmdir .claude/worktrees` when it is left empty.
4. `git pull --ff-only`.

Merging from **inside** the worktree also works and costs two refusals, both
expected and neither data loss: `gh` prints `skipping local delete` because the
branch is checked out there, and removing the worktree then reports commits that
"will discard this work permanently" — a squash commit is not a descendant of the
branch it squashed, so `discard_changes: true` or `--force` is required and is
correct. The content is in the squash commit. → #73 for the measurements.

Only now is the change done, and only now is it reported as finished.

## A research issue is different

A research issue ends in an **accepted ADR** under `docs/adr/`, and no
implementation starts before that ADR is accepted. Each change the ADR
recommends gets its own follow-up issue, opened before the ADR's pull request
merges and filed **under the research issue**:

```bash
gh issue create --parent <the research issue>
```

A follow-up found later, while one of the others is being worked, is filed the
same way. There is no list anywhere that has to be kept in step with it.

**Run the audit once the set is filed, and again before the umbrella closes.**
Those are its two moments, and nothing else invokes it:

```bash
uv run python scripts/check_issue_umbrellas.py
```

It is the only thing that notices an orphaned follow-up, a parent closed with
children still open, a parent owed a close, and a missing or stray ☂️ — GitHub
checks none of them. Exit `0` is clean. Exit `1` is problems, on stderr, each
naming an issue number. Exit `2` means the audit could not run at all — `gh`
failed, or its JSON was not the shape expected — which is a broken tool to fix,
not a finding to act on. The parentless issues it prints on **stdout** are
information and do not fail the run.

A finding is a question about the tracker, not about this branch: answer it with
`gh issue edit`, not with a commit. It reads the issues live, so it needs the
network and a token and is **not** one of the five checks.
→ ADR 0007, D7 and D9; `.claude/rules/pipeline.md`, *One file, three entry
points*, for why it is not one of the five.

Attaching the first child is what turns the research issue into an umbrella, so
the same step puts ☂️ on its title — `grooming-an-issue` has the form, and it
never comes off again.

The umbrella then outlives its ADR, which is why step 5 keeps a closing
reference off that pull request and step 7 asks who the parent was.
