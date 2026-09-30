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

## Three checks that are not in CI

- **`/context`** — `CLAUDE.md` appears exactly once under **Memory files**, with
  `AGENTS.md` inside it. Twice means something else is loading `AGENTS.md` as
  well, and the rules are in context in duplicate.
- **`/doctor prompt-audit`** — run it before promoting to `production`, as
  `.claude/skills/promoting-to-production/SKILL.md` says. It needs Claude Code
  v2.1.283 or later; below that, record that it was skipped.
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

Nothing reached the history, because `.claude/hooks/git_commit_guard.py` refuses a
message carrying `co-authored-by`, `generated with`, `claude-session` or
`claude.ai/`. The settings stop a line being offered; the hook is what makes it a
rule. If a session instruction asks for one anyway, this repository's rule wins.
