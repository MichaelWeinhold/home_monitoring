---
name: using-the-raspberry-pi
description: How an agent reaches the Raspberry Pi over SSH — run scripts/pi_preflight.py first, observe freely, change only through the deploy path, never print a secret, reach it over the tailnet when mDNS does not resolve, say plainly when it cannot be reached at all, and run the end-to-end sleep test. Use whenever something on the Pi needs looking at or changing.
---

# Reaching the Pi

The access is the person's own — their SSH alias, key and login, from the laptop they are
at. There is no agent account, so **the session is the control**. → ADR 0004.

## Always run the preflight first

```bash
HOME_MONITORING_PI_HOST=<alias> HOME_MONITORING_PI_ROOT=<checkout> \
    uv run python scripts/pi_preflight.py
```

Run it before the first change in a session and before any install. It prints one line
per check, stops at the first failure, and names the `docs/manual-steps/` file and
heading that fixes it. **Paste its output**, never a summary like "the preflight passed".

`--host` and `--root` override the two variables. **Neither has a default; never guess
one**, since a guessed checkout path that finds something validates the wrong directory.
→ `docs/manual-steps/reaching-the-pi-from-a-laptop.md`.

Check 3 prints the absolute path of `uv` on the Pi. **Put its directory first on `PATH`
when you run `install.sh`** — a non-interactive `ssh` command gets a minimal `PATH`.

**Every line names the principal whose access it establishes:**

- `[operator]` — checks 1–4: the person's login reaching the host, the Pi's `uv`, and a
  clean `production` deployment checkout.
- `[units]` — checks 5–6, asked *as each unit user* with `sudo -n -u <user> test`:
  write its own state directory and **not** enter another unit's, traverse the checkout,
  read `config.toml`, and execute what its `ExecStart` names **and the interpreter its
  shebang names**. → #107, #117, #498.
- `[system]` — check 7, a `note` that never fails: systemd's state and each platform
  unit's enabled and active state, restart count and start time.
- `[system]` — check 8: each world-readable hand-installed file under `/etc` hashes the
  same as its tracked file in the checkout. A promotion that changes one fails here until
  the operator re-installs it by hand. The sudoers, polkit and broker ACL files stay
  compared by hand. → #871.

**Read the failing line's principal before concluding anything.** A `[units]` failure
looks like nothing is wrong: the operator sees every file and the unit still cannot start.
→ ADR 0004, D3.

A check that cannot be performed — `sudo -n` refuses — **fails** rather than passing.

## Observe — always allowed

```
systemctl status|is-active|is-enabled|cat|list-units
systemctl show -p ActiveState,SubState,NRestarts,ExecMainStartTimestamp,Result,ExecMainStatus <unit>
journalctl -u <unit> -n <n> [--since …] [-o json]
df -h | free -h | uptime | ss -tlnp | id | ls
git -C <checkout> status|log|rev-parse|remote -v
sudo -n -u <unit user> true|test -r|-w|-x <path>
```

The last line asks the kernel whether a **unit user** may use a path; it reads no
contents. **Take that answer from this line, never from `stat` output.** → ADR 0004, D2.

**`systemctl is-active` is not health.** With `Restart=on-failure` a crash-looping unit
reads as active between attempts: never report "it is up" without `NRestarts` and the
journal beside it. → ADR 0001, D6.

## Change — only these, and only on platform units

```
git -C <checkout> pull
<checkout>/deploy/systemd/install.sh
systemctl start|stop|restart|enable|disable <platform unit>
```

**Leave `pi-sleep.service` and `platform-updates.service` out of the set.** Restart the
first only through `install.sh`, since a restart inside an open window halts the board.
Run the second's `check-config` directly, with no `sudo`, and a real run as the operator's
password `sudo systemctl start`, since nothing non-interactive starts it. → ADR 0008, D9;
ADR 0018, D2; `docs/manual-steps/ssh-and-sudo.md` for both by-hand checks.

**`journal-archive.service` takes no `stop` or `restart`.** Its `ExecStop=` is the
archive, so either one archives in the middle of a boot. → ADR 0011, D2.

→ `.claude/skills/promoting-to-production/SKILL.md` for installation.

## `sudo` on the Pi is an allowlist, not a blanket

Only the deploy path's verbs are passwordless, each pinned to an exact argument vector.
→ `docs/manual-steps/ssh-and-sudo.md`; ADR 0004, D10.

- **`sudo: a password is required` is a missing allowlist entry, not a broken Pi.** Spell
  the unit in full — `briefing-agent.service`, never `briefing-agent`. **A new platform
  unit needs a new allowlist line** before it can be started this way.
- **`sudo ss -tlnp` asks for a password.** Plain `ss -tln` lists the ports without process
  names. `journalctl -u` needs no `sudo`.
- **Anything outside the list fails rather than prompting.**

## Ask — everything else, on an explicit yes

`apt`, `rm`, `useradd`, `mosquitto_passwd`, an editor, a redirect into `/etc`, a one-off
`pip`. **The operator types each `sudo` among them**, with the password; one sent from
this side is refused and alerts the phone. The monthly `apt upgrade` is
`.claude/skills/upgrading-the-pi/SKILL.md`.

1. **Name the command**, say what it changes and whether it is reversible, and wait for
   an answer. "May I work on the Pi" is not an ask. A yes covers one command.
2. **Write what it did into `docs/manual-steps/<slug>.md` in the same change** — the
   command as run and the state it left — and its output into the issue when it changes
   the work. → kit ADR 0010, D4.

**The Pi's state must stay derivable from the tip of `production` plus
`docs/manual-steps/`.** A yes without step 2 leaves it as underivable as running the
command unasked. → ADR 0004, D2.

**A step this side cannot verify stays the person's**: the ask says so, and no report
claims it succeeded.

## Never print a secret

The Pi holds `/etc/credstore`, every credential a unit reads, and a state database of mail
refresh tokens encrypted with one of them.

- **Read whether a credential reached its unit from `journalctl -u <unit>`**, never from
  `/etc/credstore`: a start that lacks one logs `Couldn't read inherited credential
  '<store>'`. No allowlist entry reads that directory, so `sudo ls` or `sudo wc -c` there
  is refused and alerts the phone. → #937.
- **Ask `systemctl show` only for the properties the observe set names**, never bare and
  never `env`; both print `Environment=` lines.
- The preflight checks that `config.toml` exists **and that every unit user may read
  it** — `test -e` and `test -r`, never the contents.
- **Treat journal output as secret-bearing.** Read it before pasting any of it into an
  issue, a PR, a commit message or a chat message.

## Off the home network, the tailnet is the way in

`rasperypi5.local` is mDNS and resolves only on the home network; off it, the preflight
fails at check 1. **SSH over the tailnet is sanctioned** — the same alias, key and login.
→ ADR 0004, D9.

Assume neither precondition:

1. **The laptop's tunnel is up.** `Tailscale is stopped` is its normal state, not a fault.
   Turning it on is the person's — ask for it by name.
2. **The alias resolves over the tailnet, and its host key is known under that name.**
   The preflight connects with `StrictHostKeyChecking=yes`; both belong in
   `~/.ssh/config`.
   → `docs/manual-steps/reaching-the-pi-from-a-laptop.md`.

When a precondition is unmet, name which one and stop.

## The end-to-end sleep test

Run it after any change to the enactor, `pi-sleep.service`, or the host's boot path. It
halts the board, so it is an **Ask**: name it, wait for the yes, and write the run into
its issue. → ADR 0008.

**Take every reading off the disk, none off the network** — a `ping` cannot tell a board
that woke from one that never came back.
→ `docs/manual-steps/raspberry-pi-host.md`, *The link this host is on*.

**1. Preconditions.** The PSU connected and switched on for the whole window; nobody
touching the board; `journal-archive.service` `active (exited)`; and `timedatectl`
reading `System clock synchronized: yes`.

```bash
HOME_PLATFORM_PROFILE=production .venv/bin/pi-sleep --config config.toml check-config
systemctl is-active pi-sleep.service
systemctl is-active journal-archive.service
ls /var/lib/home-platform-journal
```

`check-config` prints `[sleep] awake_at` from `config.toml`, and `window unknown — …
Permission denied`, since the schedule is `platform-ui`'s. → ADR 0008, D10. **Keep the
list `ls` printed.**

**2. Write a window** that opens two minutes from now and closes fifteen minutes after
that, note when it closes, and leave the board alone for twenty-five minutes. A window
under six minutes is refused, and the halt starts a second after the window opens.
→ ADR 0008, D2 and D11. Use the panel, or the
loopback route ADR 0005 D7 sanctions, with a login that names the session:

```bash
curl -s -X POST -H "Tailscale-User-Login: <login>" \
    -H "Content-Type: application/json" \
    --data '{"sleep":{"days":["<weekday>"],"start":"<HH:MM>","end":"<HH:MM>"}}' \
    http://127.0.0.1:8080/api/settings/power
```

`200` is the answer. A `422` names in `reason` why the window was refused, and nothing
was saved. **Read the window back**; `next.at`, with `next.change` `sleep`, is the halt:

```bash
curl -s -H "Tailscale-User-Login: <login>" http://127.0.0.1:8080/api/settings/power
```

⚠️ Nothing happens in a boot's first minute: the clock gate holds the enactor off until
the clock is synchronised. → ADR 0008, D8.

**3. On return, read these five and nothing else:**

| Read | What it establishes |
|---|---|
| `cat /proc/uptime` beside `date` | the real boot time, as `date` minus uptime. Journal timestamps and `ExecMainStartTimestamp` are the pre-NTP anchor early in a boot → ADR 0010 D2 |
| `ls /var/lib/home-platform-journal` | a boot directory step 1's list lacks. A scheduled halt is an orderly shutdown, so it is archived. The count stays at 14 once the archive is full, since the oldest is dropped → ADR 0011 D5 |
| `journalctl --directory=/var/lib/home-platform-journal/<new boot id> -u pi-sleep.service -n 30` | `{"event": "halting until the window ends", "wakes": …}` — when the boot that went to sleep expected to be back |
| `cat /proc/driver/rtc` and `cat /sys/class/rtc/rtc0/wakealarm` | `alarm_IRQ: no`, `alrm_pending: no`, `wakealarm` empty — the alarm fired and cleared itself |
| `systemctl show pi-sleep.service -p ActiveState -p NRestarts` | `active` and `NRestarts=0` on the boot that came back |

**4. Decide which of four outcomes it was:**

| Outcome | What the disk says | What it is |
|---|---|---|
| **Woke on time** | a new archive directory holding `halting until the window ends`, and a real boot time within ~15 s of its `wakes` value | **a pass** |
| **Woke on time, `wlan0` did not reassociate** | the same, once anybody can read it | **also a pass.** ⚠️ A `ping` calls it a failure |
| **Did not wake** | nothing readable until the board is powered on by hand; then the archive directory **is** there, and the boot time is the button press, well past `wakes` | the one unrecoverable state. ⚠️ The recovery is the power button, which is why `halt` is in no allowlist |
| **Did not halt** | no new archive directory. The live `journalctl -u pi-sleep.service` says `the clock is not synchronised`, `outside every sleep window`, `the window would cover a time in [sleep] awake_at`, `the wake is less than 5 minutes away` or `the wake alarm did not take` | the test did not run. Fix the schedule or the clock, and run it again |

Tell rows two and three apart by the real boot time against the archived `wakes` value.

**5. Clear the window** — part of the test, since a window left in place halts the board
again on its next matching night:

```bash
curl -s -X POST -H "Tailscale-User-Login: <login>" \
    -H "Content-Type: application/json" --data '{"sleep":null}' \
    http://127.0.0.1:8080/api/settings/power
```

`200` is the answer, with `schedule.sleep` `null`.

## When the Pi cannot be reached

Say so and stop. **Answer only from what you read on a host you reached**, never from
memory. State what failed, and what would make it work.
