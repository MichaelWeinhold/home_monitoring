---
name: promoting-to-production
description: How main is promoted to production in this repository — merge commit only, docs/MANUAL_STEPS.md checked first, deployment by hand with install.sh, and a failed install rolled back rather than left half-applied. Use when a change is ready to run on the Pi.
---

# Promoting `main` to `production`

**`main` is integration.** Work may land there before it is ready to run on the Pi. The
pipeline must be green, but the Pi need not track `main`, and a change on `main` that
would not deploy cleanly is not an incident.

**`production` is what the Pi runs.** Never commit to it directly; it only moves forward
from `main`.

## Before promoting

1. **`main` is green**, and the change is ready to run on the Pi — not merely merged.
2. **Check `docs/MANUAL_STEPS.md` and the files it indexes.** A config change or
   console action the promotion needs is written there *before* the promotion.
3. **Run `scripts/pi_preflight.py`** and keep its output. The deployment checkout must be
   clean and on `production` before anything is pulled into it.
   → `.claude/skills/using-the-raspberry-pi/SKILL.md` for reaching the Pi.
4. **Run `uv run python scripts/prompt_audit.py`** and read the report. It proposes edits
   to the instruction files and applies none.

   **Never type the command it wraps into a session.** The script runs
   `claude -p "/doctor prompt-audit"` itself; `prompt-audit` is an argument to the
   `/doctor` slash command, not a subcommand of the `claude doctor` CLI. It needs Claude
   Code **v2.1.283 or later** and the bundled `claude-api` skill enabled.

   | Exit | Meaning | Then |
   |---|---|---|
   | `0` | the audit ran, read-only (`--tools` and `--strict-mcp-config`) | take a proposal as its own issue and branch |
   | `3` | it could not run — `claude` absent, too old, an answer under ten lines, or the bundled `claude-api` skill off: `CLAUDE_CODE_DISABLE_BUNDLED_SKILLS` set, or `disableBundledSkills` true in `.claude/settings.json` or `.claude/settings.local.json`, which the script reads here and under `~/.claude/` | put the sentence it names in the promotion PR |
   | `1` | `claude -p` itself failed | fix the tool; the step is not ticked |

   The audit reads `CLAUDE.md`, `AGENTS.md` and their imports, `.claude/rules/`,
   `.claude/skills/*/SKILL.md`, and any commands, agent definitions and output styles. It
   never reads `docs/`, so `docs/MANUAL_STEPS.md` stays step 2's job. A finding from a
   laptop's `~/.claude/` belongs to that laptop, not to a PR here.
   → `.claude/rules/pipeline.md`, *What is deliberately not checked*.

## The promotion

Open a PR from `main` into `production` and merge it with a **merge commit**, so `main`'s
history is not rewritten. → `AGENTS.md`, *How work happens here*;
`docs/manual-steps/before-every-promotion-to-production.md`.

## Deploying

Deployment is mandatory on `production` alone, and is run by hand on the Pi:

```bash
git pull && PATH=<uv dir>:$PATH ./deploy/systemd/install.sh
```

`<uv dir>` is the directory of the **`uv` the preflight printed** — check 3 prints the
whole `PATH=` form. Without it, a non-interactive `ssh` command's minimal `PATH` stops
`install.sh` at `uv is not on PATH`. The line
switches no branch: the preflight's check 4 has already refused anything but a clean
`production` checkout.

**This is the only way the Pi is updated.** No platform process triggers it and no
pipeline reaches the device, so `production.yml` carries no install job. → ADR 0001, D1.

## When an install fails

On `production` a failed install is an **error**: roll back to the previous `production`
commit rather than leaving it half-applied. **First read why it failed.** A unit that did
not report ready because the Pi's Wi-Fi dropped DNS or Telegram is the link failing, not
the release: re-run `install.sh`, which is idempotent.
→ `docs/pi-history/2026-10-09-pi-went-silent.md`.

The running systemd unit always corresponds to the tip of `production`.
