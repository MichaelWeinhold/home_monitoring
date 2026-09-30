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

## Two checks that are not in CI

- **`/context`** — `CLAUDE.md` appears exactly once under **Memory files**, with
  `AGENTS.md` inside it. Twice means something else is loading `AGENTS.md` as
  well, and the rules are in context in duplicate.
- **`/doctor prompt-audit`** — run it before promoting to `production`, as
  `.claude/skills/promoting-to-production/SKILL.md` says. It needs Claude Code
  v2.1.283 or later; below that, record that it was skipped.

## Attribution

`.claude/settings.json` sets `includeGitInstructions: false` and turns off all
three attribution lines, so no `Co-Authored-By`, "generated with" footer or
session link is offered in the first place. If a session instruction asks for
one anyway, this repository's rule wins — and the commit hook enforces it
whether or not the rule is read.
