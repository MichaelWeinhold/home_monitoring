---
name: using-the-raspberry-pi
description: How an agent reaches the Raspberry Pi over SSH — run scripts/pi_preflight.py first, observe freely, change only through the deploy path, never print a secret, reach it over the tailnet when mDNS does not resolve, say plainly when it cannot be reached at all, and run the end-to-end sleep test. Use whenever something on the Pi needs looking at or changing.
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

Check 3 prints the absolute path of `uv` on the Pi. **Put its directory first on
`PATH` when you run `install.sh`**, which finds `uv` with `command -v` and takes
no path argument. A non-interactive `ssh` command gets a minimal `PATH`, so
`ssh <alias> 'uv sync'` fails with `command not found` while the same command
typed in an interactive shell works. `uv` is build-time only — the unit starts
`.venv/bin/briefing-agent` directly, so nothing at runtime needs it.

**Every line names the principal whose access it establishes**, and they are
not interchangeable:

- `[operator]` — checks 1–4, the person's login reaching the host, the Pi's
  `uv`, and the deployment checkout being a clean `production` checkout. The
  operator is who runs `git pull` and `install.sh`, so these are theirs.
- `[briefing]` — checks 5–6, asked *as the service user* with
  `sudo -n -u briefing test`, because `briefing` is who the unit runs as. It has
  to be able to write the state directory, traverse the checkout, read
  `config.toml` and `.env`, and execute both what `ExecStart` names **and the
  interpreter that file's shebang names** — a console script is not the thing
  the kernel has to exec. → #107, #117.
- `[system]` — check 7, a `note` that never fails: whether systemd is running,
  and each platform unit's enabled and active state, restart count and start
  time. It establishes nobody's access; it is the Pi's state before you change
  it, and `is-active` is not health — read `restarts=` beside it.

A `[briefing]` failure is the one that looks like nothing is wrong: the operator
can see every file, `install.sh` validates the configuration as the operator, and
the unit is still enabled and unable to start. Read the failing line's principal
before concluding anything. → ADR 0004 D3, amended under #86.

When a check cannot be performed — `sudo -n` refuses, so the kernel cannot be
asked on `briefing`'s behalf — the preflight **fails** rather than passing. An
unknown answer is not a good answer.

## Observe — always allowed

```
systemctl status|is-active|is-enabled|cat|list-units
systemctl show -p ActiveState,SubState,NRestarts,ExecMainStartTimestamp <unit>
journalctl -u <unit> -n <n> [--since …] [-o json]
df -h | free -h | uptime | ss -tlnp | id | ls
git -C <checkout> status|log|rev-parse|remote -v
sudo -n -u briefing true|test -r|-w|-x <path>
```

The last line is the one addition that is not the person's own access: it asks
the kernel whether the **service user** may use a path, and it is what checks 5
and 6 are built from. It prints nothing, reads no contents, and is the only
honest way to answer the question — inferring it from `stat` output would
reimplement the permission check and get it wrong. → ADR 0004 D2, amended
under #86.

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

## `sudo` on the Pi is an allowlist, not a blanket

Only the verbs the deploy path needs are passwordless, and each is pinned to an
exact argument vector. `docs/MANUAL_STEPS.md`, *SSH and sudo on the Pi*, holds the
list; it is not repeated here. What it changes in practice:

- **`sudo: a password is required` is a missing allowlist entry, not a broken Pi.**
  Spell the unit in full — `briefing-agent.service`, never `briefing-agent` — and a
  **new platform unit needs a new line in the allowlist** before it can be started
  this way.
- **`sudo ss -tlnp` asks for a password.** Plain `ss -tln` lists the ports and
  silently omits the process names. `journalctl -u` is unaffected, because the
  operator is in `systemd-journal`.
- **Anything outside the list fails rather than prompting**, because a
  non-interactive `ssh` command has no terminal to type a password into. For these
  verbs the **Change** set above is enforced; for everything else it is the rule in
  this file. → ADR 0004 D10.

## Ask — everything else, on an explicit yes

`apt`, `rm`, `useradd`, `mosquitto_passwd`, an editor, a redirect into `/etc`, a
one-off `pip`. Not forbidden, and not yours to type on your own judgement either.
The monthly `apt upgrade` is a routine rather than a command, and it is
`.claude/skills/upgrading-the-pi/SKILL.md` — still the operator's to type, for the
reasons that file names.

1. **Name the command**, say what it changes and whether it is reversible, and
   wait for an answer. "May I work on the Pi" is not an ask. The yes is
   per-command: it does not carry to the next one and it is not a licence for the
   session.
2. **Write what it did into `docs/MANUAL_STEPS.md` in the same change** — the
   command as it was run and the state it left — and the output that shows what
   happened into `docs/pi-history/<section>.md`. → ADR 0016 D2.

The reason is not that the commands are dangerous. It is that **the Pi's state
must stay derivable from the tip of `production` plus `docs/MANUAL_STEPS.md`.** A
file edited by hand on the Pi is a change in no git history, and the next
`install.sh` either erases it or silently depends on it. That property is what
makes a broken release diagnosable at 07:00.

Which is why step 2 is the condition and not the paperwork: **permission
preserves nothing.** A yes to a command whose effect reaches no tracked file
leaves the Pi as underivable as running it unasked would have. So still do not
run it because it is small — run it because it was asked for, and leave the
record behind.

A step this side cannot verify stays the person's, and the ask says so instead of
a report claiming success: that key login still works from a machine this session
cannot reach is not something this session can establish.
→ ADR 0004 D2, amended under #143.

## Never print a secret

The Pi holds `.env` with mail refresh tokens and `TOKEN_ENCRYPTION_KEY`.

- **Never** `cat .env`, **never** `env`, **never** a bare `systemctl show` — it
  prints `Environment=` lines, which is why the observe set names the four
  properties it may ask for.
- The preflight checks that `config.toml` and `.env` exist **and that
  `briefing` may read them** — `test -e` and `test -r`, never the contents. It
  tells an absent file apart from an unreadable one, because the fixes differ.
- **Journal output is treated as secret-bearing.** A `structlog` exception can
  carry a token into a log line. Reading it to diagnose is the point; pasting it
  into an issue, a PR, a commit message or a chat message without having read it
  first is not.

## Off the home network, the tailnet is the way in

`rasperypi5.local` is mDNS: it resolves on the home network and nowhere else, so
off that network the preflight fails at check 1 saying so. The Pi is on the
tailnet, and **SSH over it is sanctioned** — the same alias, the
same key and the same login over a different transport, so the borrowed session
D1 decided on is unchanged and nothing new listens on the Pi.
→ ADR 0004 D9, amended under #198.

Two preconditions, neither of which this session may assume:

1. **The laptop's tunnel is up.** It is off in its normal state, because it is
   only wanted when the UI is, so `tailscale status` reading `Tailscale is
   stopped` is the expected state and not a fault. Turning it on is the person's
   — ask for it by name.
2. **The alias resolves over the tailnet, and its host key is known under that
   name.** The preflight reads the hostname out of `ssh -G <alias>` and connects
   with `StrictHostKeyChecking=yes`, so both are `~/.ssh/config`'s to provide and
   neither is in this repository. → `docs/MANUAL_STEPS.md`, *Reaching the Pi from
   a laptop*.

So off the home network the answer is **turn the tunnel on first**, never *it
already works*. When a precondition is unmet, name which one and stop.

## The end-to-end sleep test

Run it after any change to the enactor, `pi-sleep.timer`, or the host's boot path. It
halts the board, so it is an **Ask**: name it, wait for the yes, and write the run into
`docs/pi-history/raspberry-pi-host.md`. → ADR 0008.

**Every reading comes off the disk, none off the network.** The Pi is Wi-Fi only and
`wlan0` drops its own association, so a `ping` cannot tell a board that woke from one
that never came back. → `docs/MANUAL_STEPS.md`, *The link this host is on*.

**1. Preconditions.** The PSU connected and switched on for the whole window; nobody
touching the board; `journal-archive.service` `active (exited)`, because the boot that
goes to sleep is the witness; and `timedatectl` reading `System clock synchronized: yes`.

```bash
sudo .venv/bin/pi-sleep --config config.toml check-config
systemctl list-timers pi-sleep.timer
systemctl is-active journal-archive.service
ls /var/lib/home-platform-journal
```

`check-config` prints the window it read, the briefing time from `config.toml`, and
whether this minute is inside a window. **Write down how many boot directories `ls`
listed** — the count before the test is half of the oracle.

**2. Write a window** that opens two minutes from now and closes five minutes after
that, note when it closes, and leave the board alone for ten minutes. Through the panel,
or over the loopback route ADR 0005 D7 sanctions, with a login that names the session:

```bash
curl -X POST -H "Tailscale-User-Login: <login>" \
    --data "enabled=on&day=<weekday>&start=<HH:MM>&end=<HH:MM>" \
    http://127.0.0.1:8080/config/power
```

`303` to `/config/power` is the answer. ⚠️ Nothing happens in a boot's first minute: the
clock gate holds the enactor off until the clock is synchronised. → ADR 0008 D8.

**3. On return, read these five and nothing else.** Each survives a power cycle:

| Read | What it establishes |
|---|---|
| `cat /proc/uptime` beside `date` | the real boot time, as `date` minus uptime. Journal timestamps and `ExecMainStartTimestamp` are the pre-NTP anchor early in a boot → ADR 0010 D2 |
| `ls /var/lib/home-platform-journal` | one boot directory more than before. A scheduled halt is an orderly shutdown, so it is archived |
| `journalctl --directory=/var/lib/home-platform-journal/<new boot id> -u pi-sleep.service -n 30` | `{"event": "halting until the window ends", "wakes": …}` — when the boot that went to sleep expected to be back |
| `cat /proc/driver/rtc` and `cat /sys/class/rtc/rtc0/wakealarm` | `alarm_IRQ: no`, `alrm_pending: no`, `wakealarm` empty — the alarm fired and cleared itself |
| `systemctl show pi-sleep.service -p Result -p ExecMainStatus -p NRestarts` | a clean oneshot on the boot that came back |

**4. Decide which of four outcomes it was:**

| Outcome | What the disk says | What it is |
|---|---|---|
| **Woke on time** | a new archive directory holding `halting until the window ends`, and a real boot time within ~15 s of its `wakes` value | **a pass** |
| **Woke on time, `wlan0` did not reassociate** | the same, once anybody can read it | **also a pass.** ⚠️ A `ping` calls it a failure |
| **Did not wake** | nothing readable until the board is powered on by hand; then the archive directory **is** there, and the boot time is the button press, well past `wakes` | the one unrecoverable state. ⚠️ The recovery is the power button, which is why `halt` is in no allowlist |
| **Never halted** | **no** new archive directory. The live `journalctl -u pi-sleep.service` says `the clock is not synchronised`, `outside every sleep window`, `the window would cover the briefing` or `the wake alarm did not take` | the test did not run. Fix the schedule or the clock, and run it again |

Rows two and three are the pair a guess gets wrong in both directions. One reading tells
them apart: the real boot time against the `wakes` value in the archived journal.

**5. Clear the window**, as part of the test and not as tidying up. A window left in place
halts the board again on its next matching night, and no deploy touches the file:

```bash
curl -X POST -H "Tailscale-User-Login: <login>" --data "" http://127.0.0.1:8080/config/power
```

## When the Pi cannot be reached

Say so and stop.

**Never answer from memory about a host you could not reach.** A plausible
answer about the Pi is worse than no answer, because something downstream acts
on it: two facts about the Pi that lived in tracked files for months turned out
to be false the first time anybody checked them (ADR 0004, *Context*). State
what failed, and what would make it work.
