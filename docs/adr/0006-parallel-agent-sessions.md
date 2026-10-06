# 6. One session, one branch — worktree isolation and a branch-intent guard

- **Status:** Accepted
- **Date:** 2026-09-30
- **Issue:** #66
- **Supersedes:** nothing. ADR 0003 decided how *one* agent is steered in this
  repository. This decides what happens when there are two of them at once.
- **Amended:** 2026-10-06 under #128, after a second incident in the same checkout. **D1 is
  narrowed and D10 is added.** Every mechanism here guards a *write*; on 2026-10-01 the
  shared tree falsified two sessions' *reads* instead, for seven minutes, while neither of
  them wrote anything. D1's exemption — worktrees are not mandatory — was written about a
  HEAD collision, and a session that only reads has no HEAD to collide. D10 states what a
  read in a shared tree may rest on. The decision itself is unchanged.

## Context

This ADR has a first-hand incident rather than a hypothesis.

On 2026-09-30, while #52 was being worked in `/Users/michi/Development/home_monitoring`, a
second Claude session merged PR #54 and cut `chore/adr-frontend-stack` for #8 **in the
same working tree**, between this session's `git checkout -b chore/adr-pi-access` and its
`git commit`. `git status -sb` had confirmed the right branch seconds earlier. The commit
reported `[chore/adr-frontend-stack 306c521]`; the push then sent `chore/adr-pi-access` at
a commit that did not contain the ADR, and the ADR itself was sitting on someone else's
branch, bound for someone else's PR.

Recovery was `git branch -f chore/adr-pi-access 306c521`, a fast-forward push,
`git reset --soft`, `git restore --staged` and an `rm` — every command chosen so that the
peer's HEAD and working tree did not move underneath it. It worked, and it is not a
procedure anyone should need twice.

Two things are worth naming about that failure. It was not caused by carelessness: the
branch was verified immediately before the commit. And no rule in this repository was
broken — `AGENTS.md`, the Definition of Done and the commit guard all permitted every
command that was run. The race is in the design, not in the discipline.

### What the request asked for, and what it turns out to be

#66 reports a GitHub-featured repository that "helps to work with multi branches so that
when I have multiple agents running in parallel they don't commit on the same branch
accidentally". It does not name the repository. **Assumption:** the class is the
git-worktree orchestrators for parallel coding agents — Maestro and its several forks,
`claude-squad`, `crystal`, `conductor`, `container-use`. They differ in the supervisor UI
and in which agents they can drive; the mechanism underneath is always the same one, and
it is `git worktree`: a second working directory on a second branch, sharing one object
store.

**The client already ships that mechanism.** Verified against the installed Claude Code
2.1.277 — its `--help`, its tool definitions and the settings schema inside the binary,
not a blog post:

| Mechanism | What it does |
|---|---|
| `claude -w/--worktree [name]` | starts a session in a fresh worktree on its own branch |
| `claude --tmux` | a tmux or iTerm2 pane per worktree; requires `--worktree` |
| `EnterWorktree` / `ExitWorktree` | the same mid-session, with keep-or-remove on exit |
| `isolation: worktree` in agent frontmatter | a subagent gets its own worktree |
| `worktree.baseRef` | `"fresh"` (default) branches from `origin/<default-branch>`; `"head"` from local HEAD |
| `worktree.bgIsolation` | `"worktree"` (default) blocks `Edit`/`Write` in the main checkout for **background** sessions until `EnterWorktree` is called; `"none"` lets them write to the shared checkout |
| `claude rm <id>` | deletes a background session's worktree when that is safe |

Two consequences of that table decide most of this ADR. First, a third-party orchestrator
would be an external dependency for something already present. Second — and this is the
gap — `bgIsolation` guards **background** sessions only. The incident above was two
*interactive* sessions, which the client does not guard and, on its own, has no reason to:
nothing tells session A that session B is holding the same HEAD.

### What is actually measured in this repository

Probed with `git worktree add .claude/worktrees/probe` on a local clone (git 2.50.1), and
confirmed in the real checkout while this ADR was being written:

| Probe | Result |
|---|---|
| `git status --porcelain` in the parent | `?? .claude/worktrees/` — untracked, **not** ignored |
| `.gitignore`, `.git/info/exclude` | no entry in either; the client adds none |
| `git add -A` in the parent | `warning: adding embedded git repository` → stages the worktree as a gitlink |
| `uv run ruff check .` | 65 files → **130** |
| `uv run ruff format --check .` | 84 files → **168** |
| `uv run mypy src scripts .claude/hooks` | unaffected — explicit paths |
| `uv run pytest` | unaffected — `testpaths = ["tests"]` |
| `uv run python scripts/check_instructions.py` | unaffected — walks `.claude/rules`, `AGENTS.md`, `CLAUDE.md` |
| `checks / secrets` | unaffected — `git ls-files` sees nothing untracked |
| after one `.gitignore` line | `git status` clean, `git add -A` harmless, ruff back to 65 and 84 |

Two of the five checks are contaminated, and they are exactly the two invoked as `.`. The
consequence is worse than duplicated work, and both sessions observed it from their own
side today: while one session's worktree exists, the other session's step 3 can fail on a
lint error that is not in its diff, that it cannot fix, and that it cannot tell apart from
its own breakage without reading the paths in the output. That is the argument for the
ignore line. It is not cosmetic.

The last row is the useful one: a single `.gitignore` entry fixes all three defects,
because ruff respects `.gitignore` by default. Verified both ways — with
`--no-respect-gitignore` the count goes back to 130.

Cost of a worktree, measured: `uv sync` 0.7 s against a warm cache, ~106 MB for its own
`.venv`. Neither `.env` nor `config.toml` exists in this checkout yet, so nothing has to
be copied into a new worktree today; once they do, each worktree needs its own.

### What the client does that is not obvious

Three behaviours observed while creating this ADR's own worktree, all of which change the
procedure rather than the decision:

- **The branch is not named what you asked for.** `EnterWorktree` with the name
  `chore/adr-agent-worktrees` produced the directory `chore+adr-agent-worktrees` and the
  branch **`worktree-chore+adr-agent-worktrees`** — neither of which is `chore/<shortname>`
  as the Definition of Done requires. `git branch -m chore/adr-agent-worktrees` fixed it,
  from inside the worktree.
- **The harness enforces the isolation.** From a worktree-isolated session the client
  refuses a git command redirected at the shared checkout before git sees it, and refuses
  any git command whose form it cannot verify as staying inside the worktree — a command
  substitution was enough, and so was a heredoc that merely quoted such a command. The
  isolation is a mechanism, not an intention, and it errs toward refusing.
- **The worktree is `locked`** in `git worktree list` while a session holds it, so a stray
  `git worktree prune` cannot take it out from under that session.

## Decision

### D1 — One session, one branch, one working tree

The invariant: **a session commits only on a branch it cut itself, in a working tree no
other session is holding.** Everything below is a way of making that true or of noticing
when it is not.

The first session in a checkout keeps it. A session that finds another already there works
in its own worktree instead. In Claude Code that check is `ListAgents` before the first
edit, and the move is `--worktree` at launch or `EnterWorktree` mid-session; for any other
agent it is `git worktree add` and a prose rule.

Worktrees are **not** mandatory for every session. One session in a repository is the
common case here, and charging it 106 MB and an extra sync buys nothing — there is no
second HEAD to collide with. What is mandatory is the check that decides which case it is.

> **Narrowed by the #128 amendment.** "No second HEAD to collide with" is a statement about
> writes. A session that shares a tree and never writes still reads through whatever `HEAD`
> that tree is on, and a peer moves it without telling anyone. So the exemption holds for
> the cost of a worktree and not for the trustworthiness of a read: a session that declines
> a worktree takes on D10 instead.

### D2 — The branch you commit on is the branch you cut, and the hook checks it

`.claude/hooks/git_commit_guard.py` gains one rule. It already sees every `Bash` call, so
it can learn a session's intent instead of being told: when the command is a branch switch
(`git checkout -b`, `git checkout -B`, `git switch -c`, a plain `git checkout <branch>` or
`git switch <branch>`), record the branch against this session. When the command is a
`git commit`, compare the current branch to the last branch this session switched to, and
refuse with exit 2 if they differ.

- The key is `session_id`, which the `PreToolUse` payload carries alongside `cwd` — both
  verified in the hooks reference.
- The record lives under `git rev-parse --git-common-dir`, so it is shared across the
  worktrees of one repository and dies with the clone. It is not in the work tree, so it
  cannot be committed.
- **No record means no opinion.** A session that never switched branches — the ordinary
  case of working on whatever was checked out — is not blocked. The guard is silent
  unless it has watched the session state an intent and then seen that intent violated.
- The refusal names the record so a legitimate override is deleting one file, never
  editing the hook. Records older than 14 days are pruned when one is written.

This is the mechanism that would have stopped the incident: the session had switched to
`chore/adr-pi-access`, HEAD said `chore/adr-frontend-stack`, and the commit would have
been refused with both names printed. It is also the only decision here that protects a
session which *skipped* D1, which is the case that actually happens.

`tests/test_git_commit_guard.py` covers it: a matching branch, a mismatched branch, no
record, a switch that changes the record, and a commit in a worktree whose branch was
renamed after the switch.

### D3 — `.claude/worktrees/` is ignored in `.gitignore`, and nowhere else

One line, with the reason beside it. It is the whole fix for the untracked noise, the
`git add -A` gitlink and both contaminated ruff invocations.

Not `.git/info/exclude`: that is per-clone, does not travel, and the next clone rediscovers
the problem. Not a second entry in `[tool.ruff]`: the ignore already covers it, and
`AGENTS.md` is explicit that nothing is stated in full in two places.

### D4 — `worktree.baseRef` is stated in `.claude/settings.json`, and `bgIsolation` is left alone

`"worktree": {"baseRef": "fresh"}`, committed with the project settings. `fresh` is
already the default, and that is precisely why it is written down: it is the setting that
makes the client's worktree agree with Definition of Done step 2 — a branch cut from an
up-to-date `main` — and ADR 0003 D5 says a rule that must hold is a setting rather than a
sentence. A future default of `head` would silently branch from whatever the laptop had.

The key is absent from the published `json.schemastore.org` copy of the settings schema, so
an editor may flag it as unknown; it is present in the installed client's own schema, with
`"fresh"` and `"head"` as the values. The follow-up issue confirms with `claude doctor`
that settings still load clean before it merges.

`bgIsolation` keeps its default. Setting it to `"none"` is the one change in this area that
would switch off a guard already protecting the shared checkout.

### D5 — The invariant is a line, the procedure is a step, the client detail is in `CLAUDE.md`

Following ADR 0003 D1 and D5 exactly, and spending as little of the always-on budget as
possible:

| Where | What it says |
|---|---|
| `AGENTS.md` | one or two lines: commit only on a branch you cut, in a tree no other session holds; if another session is there, work in a `git worktree` |
| `.claude/skills/feature-lifecycle/SKILL.md`, step 2 | the procedure — check for a peer, launch or enter a worktree, rename the branch to `<type>/<shortname>`, and remove the worktree at step 7 |
| `CLAUDE.md` | the client-specific mechanisms: `ListAgents`, `--worktree`, `EnterWorktree`/`ExitWorktree`, and that `.claude/worktrees/` is where they land |
| `.claude/hooks/git_commit_guard.py` | D2, which holds whether or not any of the above was read |

`AGENTS.md` is at 184 lines of the 200-line limit that `scripts/check_instructions.py`
enforces, so the always-on file gets the invariant and nothing else.

### D6 — A stray commit is repaired at the ref level, and the peer is told

When it has already happened, the recipe is the one that worked, and it belongs in the
skill rather than in anyone's memory: `git branch -f <your-branch> <sha>` to put the commit
where it belongs, push it, then `git reset --soft <peer-tip>` and `git restore --staged`
to put the peer's branch back. Every command operates on refs and on the index, so the
peer's HEAD and working tree stay where the peer left them. Then tell the peer — in Claude
Code, `SendMessage`.

What is explicitly **not** the recipe: `git reset --hard`, a checkout of the peer's branch,
or a force-push of anything that is not your own branch.

### D7 — No `isolation: worktree` yet, because this repository ships no agent definitions

There is no `.claude/agents/`, and ADR 0003 D6 ("no subagent yet") still holds. When the
first agent definition lands, the rule is: `isolation: worktree` if it writes, nothing if
it only reads. A read-only search agent in its own worktree pays 106 MB for nothing.

### D8 — A worktree is removed when its branch is merged

`ExitWorktree` with `remove`, or `git worktree remove`, as part of step 7 of the
Definition of Done — the same step that deletes the remote branch. Otherwise each finished
piece of work leaves ~106 MB of `.venv` and a stale branch behind, and `git worktree list`
stops being a useful answer to "who is in this repository". For background sessions,
`claude rm <id>` does it; `cleanupPeriodDays` covers orphaned subagent worktrees.

### D9 — What is honest about this, and what gets watched

**Three of the four mechanisms are Claude Code's.** `.gitignore` is git's and holds for
everyone. `ListAgents`, the worktree tooling and the commit hook are all client features,
so for a different agent D1 is prose and D2 does not run at all. This repository has one
agent in practice, and `AGENTS.md` already accepts that asymmetry for the hook; it is
stated here so it is not discovered later.

**D2 sees only what passes through `Bash`.** A branch changed by the client's own
tooling, by a `/` command, or by the person in another terminal is invisible to it, so the
recorded intent can be stale. That is why a missing or stale record allows the commit
instead of blocking it: a guard that guesses would be worked around within a day, and a
guard that is silent when it does not know is one that can stay.

**The incident is the only data point.** One race, between two sessions, on one day. If
running two sessions turns out to be rare, D1's check is a line nobody needs; if it turns
out to be normal, D1 becomes "always a worktree" and D2 becomes the thing that catches the
exception. The signal to watch is how often `ListAgents` finds a peer.

> **A second data point, added by the #128 amendment.** 2026-10-01, three sessions in the
> one checkout, which answers the question above: two sessions is normal here, not rare. It
> is not a second instance of the same race — nothing was miscommitted, and the sessions
> involved were reading. That changes what the signal is. `ListAgents` finding a peer was
> already the trigger for a worktree; what this adds is that a session count is not the
> only thing worth watching, because the damage this time was done by sessions that
> behaved correctly throughout. What wants watching is whether a report ever rests on a
> read nobody can re-derive, and that is invisible in a transcript unless the read named a
> revision. D10 is the response.

**Neither the ruff numbers nor the venv cost is a guess.** Each pair was measured before
and after on one tree, which is what makes the doubling exact; the absolute counts drift
with every file added, and drifted by one between the probe and this ADR's own worktree.
The claim that one
`.gitignore` line fixes the lint contamination depends on ruff's `respect-gitignore`
default staying true.

### D10 — In a shared tree, a read is only as good as the revision it names

Added by the #128 amendment. Two sessions in one checkout, both following this
repository's own procedures, spent part of 2026-10-01 reporting on a tree that was not on
the branch either of them believed. `git reflog --date=iso` is what showed it:

```
13:45:48  rebase (start): checkout origin/main
13:57:55  checkout: moving from main to fix/validation-error-leak
14:02:52  commit: Fix(#116): format every validation error through complaints…
14:04:15  checkout: moving from fix/validation-error-leak to main
14:04:16  pull --ff-only origin main: Fast-forward
```

**The hazard is not `git checkout -b`.** The switch at 14:04:15 and the fast-forward at
14:04:16 are `feature-lifecycle` step 7 closing a change correctly. D1 and D2 both aim at
the moment a branch is *cut*, but the tree is moved more often by the step that finishes
the work, and `pull` moves the branch the other sessions are standing on. A rule that
names only `checkout -b` is pointed at the least dangerous end of the procedure.

**Reads divide into two classes, and only one of them has a fix.**

| Class | Examples | Falsified by | Fix |
|---|---|---|---|
| Content | `cat`, `sed`, `grep -r`, `git log` with no revision | a peer's `checkout`, `pull` or `rebase` | **name a revision** |
| Live state | `git status`, `git branch --show-current`, `git worktree list`, `ListAgents`, anything about the Pi | nothing — each was true when printed | **none exists** |

A content read becomes verifiable by naming a revision: `git show <ref>:<path>`,
`git diff <refA>..<refB>`, `git ls-tree <ref>`. None of them can be falsified by another
session's `HEAD`, and each is *self-evidencing* — the command carries its own proof, so
anyone can re-run it and get the same answer. **So in a shared tree, read through a
revision rather than through the working tree.** It costs nothing.

A live-state read has no revision to name, because it reports a moment rather than
content. Naming one does nothing for it and nothing makes it checkable afterwards. Its
only honest form is a timestamped observation, re-read at the moment of use and **never
cached across a turn** — and a report resting on one says so, since a reader otherwise
cannot tell whether it can be re-derived or only re-taken.

**A remote-tracking ref moves with nobody having run `fetch`.** `origin/production` went
`fa61542` → `8118395` at 14:11:37, three seconds after a third session merged a PR, logged
as `fetch origin --quiet: fast-forward`. A peer's `gh` invocation writes remote refs as
readily as an explicit fetch, so *"nobody here ran fetch"* is not a defence — and one
session's true statement about that ref read as a flat contradiction to another's. Before
concluding a peer is wrong about a ref, establish whether your own view of it moved: a
stale premise and a false one look identical.

**Two commands answer the two questions, and neither was reached for until after the
confusion:**

```bash
git reflog show <remote-ref> --date=iso   # did my view of the remote move, and from what
git reflog --date=iso                     # was this tree ever on the branch I assumed
```

Each carries the command that wrote the ref and the transition it made, which is what
settles an attribution that otherwise comes down to whose account is believed. On
2026-10-01 it exonerated two sessions in turn, both of which had been blamed on the
strength of a plausible reading.

**A claim that predicts its own evidence is not an observation.** "The Pi is still on the
old commit" is exactly what a check would print if nobody had deployed, so finding it
confirms nothing beyond the assumption, and only the other outcome carries information.
The same goes for a peer's report received as text: it is evidence of what the peer said,
one hop from the thing itself. Count the hops before calling something verified.

## Consequences

**Coordination stops depending on vigilance.** The reason the incident happened is that
the only defence was reading `git status -sb` at the right moment, and that defence was
used and still failed. After this, two sessions in one repository do not share a HEAD, and
if they do anyway, the commit is refused rather than misfiled.

**The five checks become trustworthy again in the parent checkout.** Today, with one
worktree present, two of them lint another branch's code.

**A session that declines a worktree takes on a reading discipline instead.** That is the
#128 amendment's cost, and D10 is the only part of this ADR that is a habit rather than a
mechanism: nothing refuses a `cat` in a shared tree, and nothing can, because the identical
command is correct in a tree the session owns. D10 is therefore the weakest rule here,
which is an argument for taking the worktree rather than for trusting the habit.

**The repository writes state into `.git` for the first time.** D2's per-session record is
small, is outside the work tree and is not portable between clones — all intentional, but
it is a new kind of thing in this repository and worth noticing.

**The Definition of Done gains steps at both ends** — a peer check before the branch, a
worktree removal after the merge — which is the first time step 2 and step 7 have needed
anything that is not git.

**A worktree's branch has to be renamed by hand** until the client's naming and this
repository's convention agree. That is a small, real friction on every isolated session,
and it is the kind of thing that stops being done. If it is skipped, the branch is
`worktree-chore+x`, which the ruleset and the commit guard both accept — nothing breaks
loudly.

**Three follow-up issues**, in dependency order: **#69** the `.gitignore` line and the
`worktree.baseRef` setting (D3, D4); **#70** the branch-intent guard and its tests (D2);
**#71** the instruction changes across `AGENTS.md`, `feature-lifecycle`, `CLAUDE.md` and
the repair recipe (D1, D5, D6, D8). The first is small enough to be uninteresting and is
also the one that makes the other two comfortable to work on.

## Alternatives considered

**A third-party orchestrator** — Maestro, `claude-squad`, `crystal`, `conductor`. Rejected:
it is an external dependency for a mechanism the client ships, `AGENTS.md` says to depend
on nothing outside this repository, and the orchestrator would own branch naming, PR
creation and cleanup — three things the Definition of Done already owns and would then own
twice. **Reopened by** needing to run agents from several vendors in parallel, or by more
than about three concurrent sessions, where a supervisor view earns its own dependency.

**Container isolation per agent**, as `container-use` does. Rejected: it buys filesystem
and network isolation that a laptop with a single trusted operator does not need, and the
five checks run in seconds, so there is nothing to speed up. **Reopened by** an agent that
runs untrusted code, or by CI needing to reproduce an agent's environment exactly.

**A clone per session** instead of a worktree. Rejected: separate object stores and
separate refs, so the two clones fetch and push past each other and a `git branch -f`
repair is no longer possible; plus a full `uv sync` with no shared cache advantage.
**Reopened by** nothing — a worktree is strictly better for this.

**Always a worktree, for every session.** Rejected by D1: the single-session case is the
normal one here and pays 106 MB and an extra sync for an isolation it does not need.
**Reopened by** two or more sessions becoming routine, at which point "always" is simpler
than a conditional and the main checkout becomes a place nobody works.

**A cross-session lock — branch owned by the first session to commit on it.** Rejected in
favour of D2's per-session intent: a lock needs an expiry policy, and a stale lock from a
session that has exited blocks the legitimate next session on that branch. D2 needs no
expiry, because each session is only ever compared with itself. **Reopened by** a workflow
where two sessions deliberately share one branch and need to take turns.

**`worktree.bgIsolation: "none"`.** Rejected in D4 and named here because it is the one
setting in this area that removes protection. **Reopened by** nothing that is currently
foreseeable.

**`.git/info/exclude` instead of `.gitignore`.** Rejected in D3: per-clone, and it does
not travel.

**A ruff `extend-exclude` in addition to the ignore.** Rejected as a second statement of
the same rule. **Reopened by** ruff changing the `respect-gitignore` default, or this
repository ever setting it false — at which point the exclude is the belt and the ignore
alone is not enough.

**A CI check.** Rejected: the race is local and complete before anything is pushed. By the
time CI sees it, the commit is already in the wrong PR and the fix is history surgery, not
a red build. The guard has to be where the commit happens.

**Prose only — a line in `AGENTS.md` and nothing else.** Rejected: that is what this
repository had on 2026-09-30. Every rule in `AGENTS.md` was followed and the commit still
landed on the wrong branch, because no rule covered a HEAD that moves between two commands.
ADR 0003 D5 already decided what to do with a rule that must hold.
