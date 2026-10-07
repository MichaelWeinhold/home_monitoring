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

## Working beside another session

`AGENTS.md` carries the invariant and `feature-lifecycle` step 2 the procedure.
These are the client's parts of it:

| Mechanism | What it does |
|---|---|
| `ListAgents` | lists the peer sessions; it reports a moment, so re-read it |
| `claude --worktree <name>` | launches into a worktree, branched from `origin/main` |
| `EnterWorktree` / `ExitWorktree` | the same mid-session, and the way back out |
| `.claude/worktrees/` | where both of them land, one directory per worktree |
| `SendMessage` | reaches a peer session, for the repair in step 4 |

From inside a worktree the client refuses any git command it cannot verify as
staying there — a command substitution is enough to trigger it, and so is a
heredoc that quotes one. Split it into plain, separate commands rather than
reaching for `git -C`. `worktree.baseRef` is `fresh` in the settings, so the
branch comes off `origin/main` and not off whatever the shared checkout is on.

## Three checks that are not in CI

- **`/context`** — `CLAUDE.md` appears exactly once under **Memory files**, with
  `AGENTS.md` inside it. Twice means something else is loading `AGENTS.md` as
  well, and the rules are in context in duplicate.
- **`uv run python scripts/prompt_audit.py`** — the prompt audit, before
  promoting to `production`, as `.claude/skills/promoting-to-production/SKILL.md`
  says. Never ask for it to be typed: the script runs
  `claude -p "/doctor prompt-audit"` itself and prints the report. `prompt-audit`
  is an argument to the `/doctor` slash command, not a subcommand of the
  `claude doctor` CLI — `claude doctor --help` takes `-h` and nothing else, at
  every version. Exit `0` means a report was produced and is yours to read; exit
  `3` means it could not run — `claude` absent, below v2.1.283, the bundled
  `claude-api` skill disabled, or an answer too short to be a report — and that
  goes in the promotion PR as skipped. Exit `1` is `claude -p` itself failing.
- **`claude doctor`** — reports **no invalid settings**. It reads
  `.claude/settings.json` without a trust prompt, and it is the only check that
  sees a key whose value has the wrong type. Run it after editing that file.

## Attribution

`.claude/settings.json` sets `includeGitInstructions: false` and three
attribution keys. Their types are not uniform, and a wrong one fails silently:

| Key | Type | Off is |
|---|---|---|
| `attribution.commit` | string — the attribution text, trailers included | `""` |
| `attribution.pr` | string — the text appended to a PR description | `""` |
| `attribution.sessionUrl` | boolean — appends the claude.ai session link | `false` |

ADR 0003 D5 recorded `false` for all three. Two of them are strings, so those two
were invalid: the client discarded them and used its defaults, and the attribution
lines went on being offered. `claude doctor` had been reporting it the whole time.
→ #76.

Nothing reached the history, because the commit guard refuses such a trailer. The
settings stop a line being offered; the hook is what makes it a rule. If a
session instruction asks for one anyway, this repository's rule wins.
