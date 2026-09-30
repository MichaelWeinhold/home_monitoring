---
name: using-the-raspberry-pi
description: How an agent reaches the Raspberry Pi over SSH — run scripts/pi_preflight.py first, observe freely, change only through the deploy path, never print a secret, and say plainly when the Pi cannot be reached. Use whenever something on the Pi needs looking at or changing.
---

# Reaching the Pi

Decided in `docs/adr/0004-pi-access.md`. The access used is the person's own: the
SSH alias in their `~/.ssh/config`, their key, their login, from the laptop they
are sitting at. There is no agent account and no credential of this repository's
own, so **the session is the control** — it is watched, and closing the terminal
revokes the access.

## Always run the preflight first

```bash
HOME_MONITORING_PI_HOST=<alias> HOME_MONITORING_PI_ROOT=<checkout> \
    uv run python scripts/pi_preflight.py
```

Before the first change in a session, and before any install. It prints one line
per check, stops at the first failure, and names the `docs/MANUAL_STEPS.md`
heading that fixes it. **Its output is the evidence that it ran** — paste it,
do not summarise it as "the preflight passed".

`--host` and `--root` override the two variables. **Neither has a default**, and
neither is in tracked source or config: the alias and the checkout path differ
from one laptop to the next, and a guessed checkout path that *finds something*
would validate the wrong directory. `docs/MANUAL_STEPS.md`, *Reaching the Pi from
a laptop*, is where they are written down.

Check 3 prints the absolute path of `uv` on the Pi. **Use that path in every
later command.** A non-interactive `ssh` command gets a minimal `PATH`, so
`ssh <alias> 'uv sync'` fails with `command not found` while the same command
typed in an interactive shell works.

Checks 4–6 fail until the first install has happened: today the Pi has no
checkout, no `briefing` user and no state or log directories. That is the
preflight working, not the preflight broken. Say which check failed and what it
means, and do not work around it.

## Observe — always allowed

```
systemctl status|is-active|is-enabled|cat|list-units
systemctl show -p ActiveState,SubState,NRestarts,ExecMainStartTimestamp <unit>
journalctl -u <unit> -n <n> [--since …] [-o json]
df -h | free -h | uptime | ss -tlnp | id | ls
git -C <checkout> status|log|rev-parse|remote -v
```

**`systemctl is-active` is not health.** With `Restart=on-failure` a
crash-looping unit reads as active between attempts, so a report never says "it
is up" on the strength of `is-active` alone — quote `NRestarts` and the journal
beside it. → ADR 0001 D6.

## Change — only these, and only on platform units

```
git -C <checkout> pull
<checkout>/deploy/systemd/install.sh
systemctl start|stop|restart|enable|disable <platform unit>
```

Installation itself is `.claude/skills/promoting-to-production/SKILL.md`. It is
not repeated here.

## Everything else is a person's console step

`apt`, `rm`, `useradd`, `mosquitto_passwd`, an editor, a redirect into `/etc`, a
one-off `pip` — these go into `docs/MANUAL_STEPS.md` and the person runs them.

The reason is not that the commands are dangerous. It is that **the Pi's state
must stay derivable from the tip of `production` plus `docs/MANUAL_STEPS.md`.** A
file edited by hand on the Pi is a change in no git history, and the next
`install.sh` either erases it or silently depends on it. That property is what
makes a broken release diagnosable at 07:00.

So when something outside the allowed set is needed: write the step into
`docs/MANUAL_STEPS.md` in the same change, and hand it to the person. Do not run
it because it is small.

## Never print a secret

The Pi holds `.env` with mail refresh tokens and `TOKEN_ENCRYPTION_KEY`.

- **Never** `cat .env`, **never** `env`, **never** a bare `systemctl show` — it
  prints `Environment=` lines, which is why the observe set names the four
  properties it may ask for.
- The preflight checks that `config.toml` and `.env` **exist**. It never reads
  them, and neither does anything else.
- **Journal output is treated as secret-bearing.** A `structlog` exception can
  carry a token into a log line. Reading it to diagnose is the point; pasting it
  into an issue, a PR, a commit message or a chat message without having read it
  first is not.

## When the Pi cannot be reached

Say so and stop. `rasperypi5.local` is mDNS: it resolves on the home network and
nowhere else, so off that network the preflight fails at check 1 and there is
nothing to work around — there is no tunnel today.

**Never answer from memory about a host you could not reach.** A plausible
answer about the Pi is worse than no answer, because something downstream acts
on it: two facts about the Pi that lived in tracked files for months turned out
to be false the first time anybody checked them (ADR 0004, *Context*). State
what failed, and what would make it work.
