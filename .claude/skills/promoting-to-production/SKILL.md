---
name: promoting-to-production
description: How main is promoted to production in this repository — merge commit only, docs/MANUAL_STEPS.md checked first, deployment by hand with install.sh, and a failed install rolled back rather than left half-applied. Use when a change is ready to run on the Pi.
---

# Promoting `main` to `production`

Two long-lived branches, and they mean different things.

**`main` — integration.** Feature branches merge here. Work may land on `main`
before it is ready to run on the Pi: unfinished sources, experiments, anything
that does not yet touch the deployed unit. The pipeline must be green, but the
Pi is **not** required to track `main`, and a change on `main` that would not
deploy cleanly is not an incident.

**`production` — what the Pi actually runs.** Nothing is committed to it
directly; it only ever moves forward from `main`.

## Before promoting

1. **`main` is green**, and the change is actually ready to run on the Pi — not
   merely merged.
2. **Check `docs/MANUAL_STEPS.md`.** If the promotion needs a config change or a
   console action to go with it, that step belongs in `MANUAL_STEPS.md` *before*
   the promotion happens, not after it is discovered missing at 07:00.
3. **Run `scripts/pi_preflight.py`** and keep its output — the deployment
   checkout must be clean and on `production` before anything is pulled into it.
   `.claude/skills/using-the-raspberry-pi/SKILL.md` is how the Pi is reached at
   all.
4. **Run `uv run python scripts/prompt_audit.py`** over the instruction files,
   and read the report it prints. It reports instructions that contradict each
   other, that reference files or commands which no longer exist, or that were
   written for older models, and it proposes edits without applying any.

   **Nobody types this command into a session.** The script runs
   `claude -p "/doctor prompt-audit"` itself. `prompt-audit` is an **argument to
   the `/doctor` slash command**, not a subcommand of the `claude doctor` CLI;
   `/doctor` hands off to the bundled `claude-api` skill, which carries the audit
   itself.

   It needs Claude Code **v2.1.283 or later**, the release the argument was
   added in. Below it, and equally when the bundled `claude-api` skill is
   disabled — `skillOverrides`, `disableBundledSkills`, or
   `CLAUDE_CODE_DISABLE_BUNDLED_SKILLS` — the command audits nothing and says so
   in one sentence.

   Exit `0` means the audit ran: the report proposes edits and applies none, and
   the tools it was given can only read, so nothing it suggested has already
   happened — `--tools` makes `Read`, `Glob`, `Grep` and `Skill` the only ones
   that exist and `--strict-mcp-config` loads no connector, where
   `--allowed-tools` alone approves those four and restricts nothing. Taking a proposal is an ordinary issue and branch, not part of the
   promotion. Exit `3` means it could not run at all — `claude` absent, below
   v2.1.283, the bundled `claude-api` skill disabled, or an answer under ten
   lines, which is the command describing its own absence rather than a report —
   and the script names which; put that sentence in the promotion PR rather than
   leaving the step silently unticked. Exit `1` is none of those: `claude -p`
   itself failed, and that is a broken tool to fix, not a step to tick.

   Its scope is the instruction files that load into a session: `CLAUDE.md`,
   `AGENTS.md` and their imports, `.claude/rules/`, `.claude/skills/*/SKILL.md`,
   and any commands, agent definitions and output styles. It does not read
   `docs/` or `.claude/settings.json` — the latter because it can hold secrets —
   so `docs/MANUAL_STEPS.md` is still step 2's job, and `docs/SECURITY.md` and
   `docs/adr/` are nobody's audit but the reader's. A run on a laptop also reads
   that laptop's `~/.claude/CLAUDE.md` and user-level skills, because they load
   into the same session; those findings are the laptop's and nobody's PR here.
   → `.claude/rules/pipeline.md`, *What is deliberately not checked*, for why
   this is not a CI job.

## The promotion

Open a PR from `main` into `production` and merge it with a **merge commit** —
promotion must not rewrite what `main` already contains. Which merge types each
branch enables, and what the ruleset refuses with no bypass, are in `AGENTS.md`,
*How work happens here*; `docs/MANUAL_STEPS.md` holds the console table behind
it.

## Deploying

Deployment is mandatory on `production` alone, and is run by hand:

```bash
git pull && PATH=<uv dir>:$PATH ./deploy/systemd/install.sh
```

The line switches no branch: the preflight's check 4 has already refused
anything but a clean `production` checkout, and `using-the-raspberry-pi` lists no `git checkout`
among the commands a session may run unasked.

Run it on the Pi, with `<uv dir>` the directory of the **`uv` the preflight
printed** — check 3 prints the whole `PATH=` form. `install.sh` finds `uv` with
`command -v` and stops at `uv is not on PATH` otherwise, because a
non-interactive `ssh` command gets a minimal `PATH` while the same line typed
interactively works.

**This is the only way the Pi is updated.** No platform process triggers it and
no pipeline reaches the device — ADR 0001 D1 rejects both — so `production.yml`
carries no install job rather than a gated one. A deploy step that cannot reach
the Pi would hold `production` red, and a permanently red `production` is worse
than no automation at all.

## When an install fails

On `production` a failed install is an **error**: the release is broken. Roll
back to the previous `production` commit rather than leaving it half-applied.
**First read why it failed.** A unit that did not report ready because the Pi's
Wi-Fi dropped DNS or Telegram is the link failing, not the release, and the answer
is to re-run `install.sh` — it is idempotent. →
`docs/pi-history/2026-10-09-pi-went-silent.md`.
The running systemd unit always corresponds to the tip of `production`. On
`main` no such guarantee exists and none is expected.
