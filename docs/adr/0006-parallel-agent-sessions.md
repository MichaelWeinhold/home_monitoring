# 6. Worktrees: an ignore line, a stated base ref, and no isolated agents yet

- **Status:** Accepted
- **Date:** 2026-12-16
- **Issue:** #66
- **Supersedes:** nothing.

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

### What the client ships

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


`bgIsolation` guards **background** sessions only; an interactive session in the shared
checkout is guarded by nothing the client sets. → kit ADR 0007, D1; kit ADR 0016.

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

## Decision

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
up-to-date `main` — and kit ADR 0004, D2 says a rule that must hold is a setting rather than a
sentence. A future default of `head` would silently branch from whatever the laptop had.

The key is absent from the published `json.schemastore.org` copy of the settings schema, so
an editor may flag it as unknown; it is present in the installed client's own schema, with
`"fresh"` and `"head"` as the values. `claude doctor` confirms that settings still load clean.

`bgIsolation` keeps its default. Setting it to `"none"` is the one change in this area that
would switch off a guard already protecting the shared checkout.

### D7 — No `isolation: worktree` yet, because this repository ships no agent definitions

There is no `.claude/agents/`, and ADR 0003 D6 ("no subagent yet") still holds. When the
first agent definition lands, the rule is: `isolation: worktree` if it writes, nothing if
it only reads. A read-only search agent in its own worktree pays 106 MB for nothing.

## Consequences

**The five checks become trustworthy again in the parent checkout.** Today, with one
worktree present, two of them lint another branch's code.

## Alternatives considered

**`worktree.bgIsolation: "none"`.** Rejected in D4 and named here because it is the one
setting in this area that removes protection. **Reopened by** nothing that is currently
foreseeable.

**`.git/info/exclude` instead of `.gitignore`.** Rejected in D3: per-clone, and it does
not travel.

**A ruff `extend-exclude` in addition to the ignore.** Rejected as a second statement of
the same rule. **Reopened by** ruff changing the `respect-gitignore` default, or this
repository ever setting it false — at which point the exclude is the belt and the ignore
alone is not enough.
