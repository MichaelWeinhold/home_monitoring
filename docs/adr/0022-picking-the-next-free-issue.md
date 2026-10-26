# 22. The next free issue is computed by a script and claimed with an atomic git ref, behind a thin skill

- **Status:** Accepted
- **Date:** 2026-10-26
- **Issue:** #473
- **Supersedes:** nothing. ADR 0006 keeps two sessions off one *branch*; this keeps them off
  one *issue*, which is decided earlier, before any branch exists.

## Context

#473 asks whether a skill is worth having for "just pick the next free issue": a session is
to find out whether other sessions are working on an issue and whether it is blocked, and
work on it if neither. The operator reports needing it repeatedly.

Picking is three questions. Two already have answers in data; the third has none.

### Blocked — already machine-readable

Read on 2026-10-26 from `gh api graphql` over the 22 open issues:

| Signal | Where it is | Example |
|---|---|---|
| waits for another issue | GitHub `blockedBy` | 460, 461 and 462 wait on open 459; 442 on open 440 |
| is an umbrella | GitHub sub-issues, ☂️ in the title (ADR 0007, D11) | 343, 446, 187 |
| is parked | the `future` label | 19, 108, 109, 187, 316 |
| is research | the `research` label; the deliverable is an ADR (`AGENTS.md`) | 447, 450 |

`blockedBy` on a closed issue (440 on 438) does not block.

### "Another session is on it" — recorded nowhere a session can read

- **No open issue has an assignee**, and every session runs as the same GitHub account.
- **Branch names omit the number.** #471 was worked on `feat/log-day-range`, #450 is on
  `chore/adr-boot-ledger`. The number appears in the first commit prefix, so a branch
  without commits says nothing.
- **`ListAgents` names the peer sessions and whether they are busy**, not what they hold.
  `SendMessage` can ask, and the answer arrives on the peer's next tool round.
- **Grooming takes minutes and comes before the branch** (`feature-lifecycle` step 1), so
  two sessions told "pick the next one" at the same time both see the same issue free for
  the whole of it.

The gap is therefore a **claim**: something written at pick time, readable by every peer,
that only one session can win.

### What git already guarantees

Not probed here — a worktree-isolated session may not run git outside its own worktree —
and stated from the git documentation; the follow-up's tests confirm both against a
temporary repository.

- **`git update-ref <ref> <new> ""` creates the ref only if it does not exist**, and fails
  otherwise. An empty old value means "must not exist" (`git-update-ref(1)`).
- **Every ref outside `HEAD`, `refs/bisect`, `refs/worktree` and `refs/rewritten` is shared
  by all worktrees of one clone** (`git-worktree(1)`, *Refs*). A ref one session writes is
  visible to every other session on this machine immediately, with no network.
- **A ref may name a blob.** `git hash-object -w --stdin` stores a line of text, and the
  ref keeps it reachable.

ADR 0006, D2 already keeps per-session state under `git rev-parse --git-common-dir`; this is
the same place, reached through git rather than through a file.

## Decision

### D1 — "Free" is a predicate, and this is it

An issue is free when **all** of these hold:

1. it is open;
2. it does not carry `future`;
3. it has no open `blockedBy`;
4. it has no sub-issues — an umbrella is worked through its children;
5. no open pull request's title carries `(#<n>)`;
6. it holds no claim (D3).

A research issue with no children is free: its ADR is the work. Candidates are taken in
ascending number. An operator who names an issue overrides the order, never the claim.

### D2 — A script computes it: `scripts/next_issue.py`

The predicate is data, so it is code, not prose an agent re-derives each time. The script
reads issues and pull requests through `gh`, the way `scripts/check_issue_umbrellas.py` does,
and narrows the JSON the same way. It needs the network and a token, so it is **not one of
the five checks** (ADR 0007, D9).

| Invocation | Does |
|---|---|
| `next_issue.py` | prints the free issues, first one first, and why each other open issue is not free |
| `next_issue.py --claim --by <session>` | claims the first free issue and prints its number; on a lost race, tries the next |
| `next_issue.py --claim <n> --by <session>` | claims that issue, or names who holds it |
| `next_issue.py --release <n>` | drops a claim |

| Exit | Meaning |
|---|---|
| `0` | an issue was listed or claimed |
| `1` | nothing is free, or `<n>` is held; the reasons are on stderr |
| `2` | it could not run — `gh` failed or its JSON was the wrong shape |

### D3 — A claim is the ref `refs/claims/<n>`, created with `git update-ref … ""`

The ref names a blob holding one line, `<session name> <ISO 8601 time>`. The create is
atomic, so of two sessions claiming the same issue at once exactly one succeeds. It is
visible to every worktree of the clone and is never pushed: its scope is this machine, which
is the scope of the sessions `ListAgents` reports and `SendMessage` reaches.

The session name is the one `ListAgents` prints as "This session is …". It survives `/clear`,
so a session that clears and picks again still holds its unmerged issue, which is correct.

### D4 — Every start claims, not only a pick

`feature-lifecycle` step 1 gains the claim: a handed-over number is claimed with
`--claim <n>` before grooming. Otherwise the picker would hand another session the issue the
operator just gave this one. A claim held by a live peer stops the session, which tells the
operator who holds it.

### D5 — A claim ends with its issue, or with its holder

- **Closed issue** — every run of the script deletes the claims of closed issues, so a merge
  that closes an issue releases it with no extra step.
- **Dead holder** — only the client knows which sessions are alive, so the script cannot
  judge this. The skill (D6) compares each holder against `ListAgents` and releases a claim
  whose holder is not listed, saying so.
- **Abandoned work** — the holder runs `--release <n>` when it stops without merging.

### D6 — A thin skill is the entry point: `.claude/skills/picking-the-next-issue/SKILL.md`

The skill exists for the trigger — "pick the next issue", or `/picking-the-next-issue` —
and for D5's liveness judgement, which needs `ListAgents`. Its body is three steps: read this
session's name and the peers from `ListAgents`, release claims of absent holders; run
`next_issue.py --claim --by <name>`; hand the number to `grooming-an-issue`. It restates
none of the predicate. `AGENTS.md` gains one row in *How work happens here*.

## Follow-ups

Filed under #473:

1. `scripts/next_issue.py` with D1–D3 and D5's closed-issue pruning, and tests that run
   `update-ref` against a temporary repository with two worktrees — the claim is visible
   from both, and the second create fails (#486).
2. The skill (D6), its `AGENTS.md` row, and the claim in `feature-lifecycle` step 1 (D4)
   (#488, blocked by #486).

#473 closes when both close.

## Consequences

**A claim is invisible on GitHub.** The operator sees it with `next_issue.py`, not in the
issue list.

**Work in flight at adoption is unclaimed.** An issue with an open pull request is covered by
D1.5; one with a branch and no pull request — #450 today — is not, until its session claims
it. Claim those by hand once.

**The skill must fit the budget.** `check_instructions.py` read 970 of 1,000 on-demand lines
and 184 of 200 in `AGENTS.md` on 2026-10-26. The skill gets at most 20 lines, and the
`AGENTS.md` row gets one (ADR 0017).

**A cloud session has its own clone** and sees none of this machine's claims. `ListAgents` showed none
on 2026-10-26.

## Alternatives considered

**A skill alone, filtering with `gh` in prose.** Rejected: the predicate is re-derived by
every session, and prose cannot make a claim atomic. **Reopened by** "free" becoming a
judgement that data cannot express.

**Self-assignment, `gh issue edit --add-assignee @me`.** Rejected: every session is the same
account, so it says *taken* and not *by whom*, and the edit is idempotent — two sessions both
succeed. **Reopened by** sessions running as distinct GitHub accounts.

**An `in-progress` label.** Rejected for the same race, plus a label to clear by hand.
**Reopened by** the same condition.

**A claim comment, earliest comment wins.** Works across machines and resolves the race by
ordering, but costs a network round trip, a comment per claim and another per release.
**Reopened by** sessions on a second machine or in the cloud working this repository; it is
the preferred replacement for D3 then.

**The issue number in the branch name, `feat/473-…`.** Rejected as the claim: the branch is
cut after grooming, too late, and two different short names do not collide. **Reopened by**
the branch moving before grooming.

**The commit guard records claims.** Rejected: the hook sees commands, and a claim is an
intent that no git command expresses. **Reopened by** D3 proving unreliable in use.

**A GitHub Project board with a status column.** Rejected: a second record to keep in step,
and `gh project` needs the `read:project` scope, which the token lacks. **Reopened by** the
operator adopting a board for planning.

**An external orchestrator** — `claude-squad`, Maestro and the like (ADR 0006, *Context*).
Rejected: they isolate worktrees and do not pick issues, and `AGENTS.md` permits no
dependency outside this repository. **Reopened by** nothing short of that rule changing.
