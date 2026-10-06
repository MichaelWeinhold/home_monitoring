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
4. **Run `/doctor prompt-audit`** over the instruction files. `prompt-audit` is
   an argument to the `/doctor` slash command — not a subcommand of the
   `claude doctor` CLI, which has none — and it is interactive, so promotion is
   where it runs rather than CI. Requires Claude Code v2.1.283 or later, where
   the argument was added; below that version, note that it was skipped. It is
   also skipped, with the same note, when the bundled `claude-api` skill it
   hands off to is disabled: the command then reports its own absence and
   audits nothing. It reads the instruction files only — `docs/` is outside its
   scope, so `docs/MANUAL_STEPS.md` is still step 2's job.

## The promotion

Open a PR from `main` into `production` and merge it with a **merge commit**.

`production` takes a merge commit **only** — promotion must not rewrite what
`main` already contains, which is why squash and rebase are off there and on for
`main`. The ruleset enforces this with no bypass: no direct pushes, no force
pushes, no deletion, and `checks / check` plus `checks / secrets` green on an
up-to-date branch. `docs/MANUAL_STEPS.md` holds the full table.

## Deploying

Deployment is mandatory on `production` alone, and is run by hand today:

```bash
git checkout production && git pull && ./deploy/systemd/install.sh
```

Run it on the Pi, with the **absolute `uv` path the preflight printed**. A
non-interactive `ssh` command gets a minimal `PATH`, so a bare `uv` there fails
with `command not found` while the same line typed interactively works.

**This is the only way the Pi is updated.** No platform process triggers it and
no pipeline reaches the device — ADR 0001 D1 rejects both — so `production.yml`
carries no install job rather than a gated one. A deploy step that cannot reach
the Pi would hold `production` red, and a permanently red `production` is worse
than no automation at all.

## When an install fails

On `production` a failed install is an **error**: the release is broken. Roll
back to the previous `production` commit rather than leaving it half-applied.
The running systemd unit always corresponds to the tip of `production`. On
`main` no such guarantee exists and none is expected.
