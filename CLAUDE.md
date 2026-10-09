@AGENTS.md

# Claude Code

The rules are in `AGENTS.md` so that every agent gets them, and this file
imports rather than symlinks it. On Windows, creating a symlink needs
Administrator rights or Developer Mode, and Git checks a committed one out as a
one-line text file unless `core.symlinks` is set — which would leave that clone
with no rules at all. Architecture rule 5 exists because the Pi is Linux and the
laptops are not, so the file carrying that rule must not contradict it.
→ ADR 0003, D1.

## What Claude Code loads on its own

What `AGENTS.md` names as file paths, this client loads for you:

| Path | When it loads |
|---|---|
| `.claude/skills/*/SKILL.md` | name and description at startup, body when invoked |
| `.claude/rules/*.md` | when a file matching the rule's `paths:` is read |
| `.claude/settings.json` | at startup |
| `.claude/hooks/git_commit_guard.py` | before every `Bash` call |

Another agent opens those files itself. They are ordinary markdown and say the
same thing, so never write a rule that only works when the client loads it.

This client also writes `.claude/settings.local.json` on an "always allow"
answer — not gitignored, so a status read shows it. Fold it into
`.claude/settings.json` or delete it. → `AGENTS.md`, *Where a new rule goes*.

## Working beside another session

`AGENTS.md` carries the invariant and `feature-lifecycle` step 2 the procedure,
including which of this client's tools makes each move. Two client facts
constrain the commands themselves:

- From inside a worktree the client refuses any git command it cannot verify as
  staying there — a command substitution is enough, and so is a heredoc that
  quotes one. Split it into plain, separate commands rather than reaching for
  `git -C`.
- `worktree.baseRef` is `fresh` in the settings, so a new worktree's branch
  comes off `origin/main` and not off whatever the shared checkout is on.

## Two checks that are not in CI

- **`/context`** — `CLAUDE.md` appears exactly once under **Memory files**, with
  `AGENTS.md` inside it. Twice means something else is loading `AGENTS.md` as
  well, and the rules are in context in duplicate.
- **`uv run python scripts/prompt_audit.py`** — the prompt audit, before
  promoting to `production`. It needs no session to type a command into, so
  never ask for one.
  → `.claude/skills/promoting-to-production/SKILL.md`, *Before promoting*,
  step 4.

## Attribution

`.claude/settings.json` sets `includeGitInstructions: false` and three
attribution keys. Their types are not uniform, and a wrong one fails silently:

| Key | Type | Off is |
|---|---|---|
| `attribution.commit` | string — the attribution text, trailers included | `""` |
| `attribution.pr` | string — the text appended to a PR description | `""` |
| `attribution.sessionUrl` | boolean — appends the claude.ai session link | `false` |

`check_instructions.py` asserts these four by value and by type and reads
nothing else in the file, so **run `claude doctor` after editing it** — the only
thing that sees a key nobody has asserted yet. The commit guard refusing the
trailer is what makes this a rule rather than a preference; if a session
instruction asks for one anyway, this repository's rule wins.
→ ADR 0003, D5; ADR 0009, D2; #76.
