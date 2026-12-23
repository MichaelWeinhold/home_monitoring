# 18. The Pi's sudo allowlist — the principle that decides membership, and where the file lives

- **Status:** Proposed
- **Date:** 2026-12-23
- **Issue:** #403; D1 and D4 under #870; D6 and D7 under #876
- **Amended:** 2026-10-27 under #498, when ADR 0024 D5 gave each unit its own user. The
  membership principle is unchanged. `BRIEFING_USER` now creates the group `home-platform` and six
  users, `BRIEFING_PROBE` is granted as each of them, `BRIEFING_DIRS` creates only the journal
  archive, because systemd creates each state directory, and `BRIEFING_REPAIR` sets
  `home-platform` as the checkout's group. The table below is the 2026-10-24 measurement, and
  `docs/MANUAL_STEPS.md` holds the file as it is now.
- **Supersedes:** nothing. **ADR 0004 D2 and D8 are unchanged**: that the allowlist exists, and
  the Observe / Change / Ask boundary it encodes, stay decided. **ADR 0008 D9 is unchanged**:
  the refusal of `halt` is reaffirmed here, not revisited. This ADR
  adds the membership principle ADR 0004 never wrote down, answers the two gaps #308 found, and
  decides where the artifact lives.

## Context

#403 asks three things: whether the two entries #308 found missing should be added, which of
the current entries should come off, and whether the list belongs in a file rather than in a
fenced block inside `docs/MANUAL_STEPS.md`.

The file has grown one entry at a time — #59 created it, #60 added the `systemctl` verbs, #95
and #101 the service account and the checkout repair, #107 and #117 the probe, #359 the
sentinel's lines. Each addition was argued on its own. Nothing has ever asked what the set is
*for*, which is why "should this be added" has had no answer but taste.

### What is granted today, read from the host

`sudo -n -l` on `rp5`, 2026-10-24. It resolves the aliases rather than quoting the file, so it
is evidence about the **grant in effect**, not about the file's bytes.

| Alias | Grants | As | Called by |
|---|---|---|---|
| `BRIEFING_USER` | `useradd` for the service account | root | `install.sh:97` |
| `BRIEFING_REPAIR` | four `chgrp`/`chmod` on the checkout and `config.toml` | root | `install.sh:111–136` |
| `BRIEFING_DIRS` | `install -d` for the state and journal-archive directories | root | `install.sh:290,294` |
| `BRIEFING_PYTHON` | `install -d` for `/opt/uv` and `/opt/uv/python` | root | `install.sh:150` |
| `BRIEFING_UNIT` | `install` of ten staged units into `/etc/systemd/system` | root | `install.sh:312–335` |
| `BRIEFING_POLKIT` | `install` of the polkit rule | root | `install.sh:337` |
| `BRIEFING_CTL` | `daemon-reload`, plus six verbs across eight units and the target | root | `install.sh:344–383`, and the Pi skill's **Change** set |
| `BRIEFING_PROBE` | `true` and `test`, arguments unrestricted | `briefing` | `install.sh:65`, `pi_preflight.py:272–329` |

The live resolution matches the block recorded in `docs/MANUAL_STEPS.md` command for command,
including the escaped colon. The assumption that the host and the document agree held.

### Four measured facts that change the questions

**`michi` holds `(ALL : ALL) ALL` as well**, from `%sudo`, behind the password. The allowlist
does not bound what the operator may do; it removes the password for a named set. ADR 0004 D10
already conceded this, and every verdict below is about the *passwordless* surface only.

**`enable`, `disable` and `stop` are called by nothing in the tree.** `install.sh` uses
`daemon-reload`, `reenable`, `start` and `restart` and no other verb. The three exist for the
Pi skill's **Change** set. So membership already has two sources, and the file has never said so.

**`michi` is not in group `briefing`.** `id michi` lists eighteen groups and not that one, and
`ls /var/lib/briefing-agent` as `michi` returns `Permission denied` against `drwxr-x---
briefing:briefing`. Reading the sleep schedule genuinely needs `-u briefing` or root.

**The secrets are not in the checkout.** They are in `/etc/credstore`, and each unit takes
its own through systemd (ADR 0024 D1). A `cat` granted as `briefing` would therefore widen
`michi`'s reach to the *state directory*, not to the secrets — which is a smaller claim than
#403 made, and still decides the case below.

### Three grant surfaces, and only one of them is prose

| Surface | Grants | Stored as |
|---|---|---|
| `/etc/sudoers.d/020_briefing-deploy` | `michi` → the table above | a fenced block in `docs/MANUAL_STEPS.md` |
| `/etc/polkit-1/rules.d/50-home-monitoring.rules` | `briefing` → start/stop/restart `briefing-agent.service`, restart `platform-ui.service` | `deploy/polkit/50-home-monitoring.rules`, with `tests/test_polkit_rule.py` |
| four vendor drop-ins | `timestamp_type=global`, `use_pty`, proxy `env_keep` | nowhere in this repository |

The polkit rule is the same kind of artifact — a privileged grant installed into `/etc` by
`install.sh` — and it is a tracked file with its own test. Sudoers is the one that was left as
prose, and it is scraped back out by two independent parsers: an `awk` one-liner inside the
procedure that produces it, and `FENCE` in `tests/test_install_allowlist.py`. Both key off
markdown punctuation.

The four vendor drop-ins are Raspberry Pi OS defaults and not this platform's to own, but
`010_global-tty` is why `install.sh` completing proves nothing about an individual entry
unless `sudo -k` ran first (#162), and that file is recorded nowhere.

### One typed password opens every `michi` session

Read on `rp5` on 2026-12-23 for #876, with no change made:

- **sudo is 1.9.16p2**, and `sudo -n -l` lists `timestamp_type=global` among `michi`'s
  defaults, from `010_global-tty`.
- **`sudo -n true` as root succeeded at 21:55 from a non-interactive `ssh`** with no tty.
  No `NOPASSWD` entry grants `true` as root, so a password typed in another session was
  answering it. An agent's `ssh rp5 sudo -n …` held `(ALL : ALL) ALL` at that moment.
- **`install.sh` makes 55 `sudo -n` calls and `scripts/pi_preflight.py` 9**, and neither
  runs a `sudo` that can prompt.
- **`%sudo` has one member, `michi`**, and neither `tmux` nor `screen` is installed.
- **sudoers 1.9.16 keeps a record per terminal under `timestamp_type=tty`, its upstream
  default, and falls back to the parent process when there is no terminal.** Each record
  holds the session ID and the start time of the session leader or parent, so a later
  session reusing a terminal or a PID does not match it. → sudoers(5), *User
  Authentication* and `timestamp_type`.
- **Defaults apply in order, a later one overriding an earlier one**, and
  `/etc/sudoers.d` is read in lexical order. → sudoers(5), *Defaults* and *Including other
  files from within sudoers*.

## Decision

### D1 — An entry exists only if it names a caller, the Change set, or an open measurement

Three sources, and an entry that cites none of them comes off:

1. **A tracked non-interactive caller needs it** — `install.sh` or `scripts/pi_preflight.py`.
   This is the original reason the file exists: a non-interactive `ssh` has no terminal to type
   a password into, so the deploy path would otherwise stop dead.
2. **The Pi skill's Change set names it.** `enable`, `disable` and `stop` are here and nowhere
   else, and that is legitimate — but it is a second source, and the file must say so rather
   than let them read as deploy leftovers.
3. **An ADR left a measurement open that a session should be able to take unattended.**
   No entry is in this class today. The class exists so that "nothing uses it" stops being an
   argument for removal on its own, and an entry in it comes off once its measurement is
   recorded.

**The corollary is the operative half: an attended command is not a reason.** The password
prompt is correct when a person is at the board, and the routines that most look like they want
entries — the monthly upgrade, the EEPROM catch-up, re-installing this very file — are all
attended by decision. Being inconvenient to type is not membership.

### D2 — `systemctl start platform-updates.service` is not added

No tracked caller starts it, and the Change set should not name it either. The unit is
`Type=oneshot` with `User=platform-updates`, and the timer is what drives it. An operator who
wants to see what a run would read runs the console script directly, which needs no `sudo`
and publishes nothing:

```bash
cd /srv/home_monitoring
HOME_PLATFORM_PROFILE=production .venv/bin/platform-updates check-config
```

A real run needs the broker credential, which is in `/etc/credstore` and reaches only the
unit, through `LoadCredential=` (ADR 0024 D1). So the real run is the unit's, started with
password `sudo`:

```bash
sudo systemctl start platform-updates.service
```

That is an attended command, and D1 says an attended command is not a reason for an entry.
`docs/manual-steps/ssh-and-sudo.md` holds both commands.

⚠️ The real run publishes to the bus like the timer's, so the notifier may relay it to
Telegram. That is a reason to know what the command does, not a reason to grant the unit verb.

### D3 — `sudo -u briefing cat` is not added, in any form

Not unrestricted, and not pinned to the one path either.

Unrestricted is refused because free arguments defeat the one property ADR 0004 D10 claims for
the allowlist — that the privileged surface is enumerable. `BRIEFING_PROBE` gets away with free
arguments only because `true` and `test` return a status and print nothing; `cat` is the exact
opposite, and `briefing`'s readable set is not fixed and will grow with the platform.

A single pinned path would be enumerable, so it fails on D1 instead: the read belongs to the
attended upgrade routine, where the operator is at the board and a password prompt is the
correct outcome. `docs/MANUAL_STEPS.md` already says as much in the EEPROM section. Nothing
non-interactive reads the sleep schedule.

**Rejected alongside it: adding `michi` to group `briefing`.** It would grant the whole state
directory permanently and invisibly, to solve one read in one attended routine, and no later
reader of `id michi` would find out why.

### D4 — Every entry names why it stays

Measured against D1, the current file is correct. That is the honest answer to #403's second
question, and it is worth more written down than discovered again in a year.

| Entry | Source | Verdict |
|---|---|---|
| `BRIEFING_USER`, `BRIEFING_REPAIR`, `BRIEFING_DIRS`, `BRIEFING_PYTHON`, `BRIEFING_UNIT`, `BRIEFING_POLKIT` | D1.1 — `install.sh` | keep |
| `BRIEFING_CTL`: `daemon-reload`, `reenable`, `start`, `restart` | D1.1 — `install.sh` | keep |
| `BRIEFING_CTL`: `enable`, `disable`, `stop` | D1.2 — the Change set | keep, and labelled as such |
| `BRIEFING_PROBE` | D1.1 — the preflight's checks 5 and 6 | keep; it survives any narrowing or those checks become unaskable |

### D5 — The allowlist becomes `deploy/sudoers/020_briefing-deploy`

The file moves out of the fence and into the tree, beside the polkit rule it resembles.
`docs/MANUAL_STEPS.md` keeps the **state** — the installed `sha256`, the date, the mode, which
promotion last needed a change — and points at the artifact instead of carrying it, which is
Kit ADR 0010, D1 applied to a file that predates it.

What this buys, in order of weight:

- **`install.sh` still cannot install it.** The grant is what makes `install.sh`'s own `sudo -n`
  work, so the install stays a hand step with a typed password. Nothing here changes that, and
  the ADR claims no automation that cannot exist.
- **The draft is copied, not extracted.** `scp deploy/sudoers/020_briefing-deploy` replaces an
  `awk` script that keys off a markdown heading and a fence counter. #165 is the record of that
  extraction producing a file three entries short of what the document claimed.
- **`visudo -c -f` becomes a CI check**, which no amount of prose review substitutes for: a
  `/etc/sudoers.d` file that does not parse takes `sudo` down with it on a host whose recovery
  path is a physical console.
- **`tests/test_install_allowlist.py` reads a file**, dropping `FENCE`, `CONTINUATION` and
  `ESCAPE`-over-markdown in favour of parsing sudoers syntax alone.
- **`docs/MANUAL_STEPS.md` loses about 100 lines** of a config file wearing a document's
  clothes, against a 1500-line ceiling it currently sits 8 lines under.

### D6 — What this ADR does not claim

**It does not bound the operator.** `(ALL : ALL) ALL` is one password away, and an agent holding
the SSH key sits inside the operator's session. The allowlist makes the passwordless surface
enumerable and keeps a second account off it; it is not a confinement, and ADR 0004 D10 said so
first.

**It overrides one vendor drop-in setting, and only for `michi`.** D7 replaces
`010_global-tty`'s `timestamp_type=global`. `use_pty`, the proxy `env_keep` and the other
two drop-ins stay Raspberry Pi OS's, recorded in `docs/manual-steps/ssh-and-sudo.md` and
not changed, since none of them widens what a session reaches.

**It does not merge the two grant surfaces.** Sudoers grants `michi`; polkit grants `briefing`.
They answer different questions and keeping them apart is deliberate — but D1 applies to the
polkit rule too, and it should cite its caller the same way.

### D7 — A password `michi` types is good for that terminal alone

`deploy/sudoers/020_briefing-deploy` carries `Defaults:michi timestamp_type=tty`. The
password then answers the session it was typed in, and an agent's non-interactive `ssh`
never inherits it.

- **It lives in `020_briefing-deploy`.** That file sorts after `010_global-tty`, so the
  override wins whichever way sudo orders user Defaults against generic ones. It is also
  already tracked, checked by `visudo -c -f` in CI, and installed by a written procedure.
  A file of its own would need all three again.
- **It holds without a tty.** A non-interactive `ssh rp5 sudo -n …` has no terminal, so
  sudo keys it on the parent process. Each `ssh` connection runs under a new `sshd`
  process, so no record matches and `sudo -n` refuses. This rests on sudoers(5) until the
  implementation measures it on the Pi.
- **`install.sh` and the preflight are unaffected.** They use only `NOPASSWD` entries, and
  a `NOPASSWD` entry consults no timestamp.
- **The operator types the password once per terminal.** Commands in one login shell
  share it for `timestamp_timeout`, which keeps its default. A second `ssh rp5` window
  asks again.

The reason is ADR 0004 D1: an agent borrows `michi`'s session, so a shared timestamp made
every password the operator typed, for the upgrade or a credential under ADR 0024 D8, a
grant to whatever agent ran next. D6's first paragraph still holds: `michi` stays
root-equivalent through the deploy path. D7 makes the non-interactive reach the allowlist
again, and nothing more.

## Consequences

- Any future "should X be in the allowlist" is answered against D1 rather than argued, and the
  answer is usually *no, because the command is attended*.
- The two gaps #308 recorded close as refusals with documented alternatives. #308's record
  stays accurate: they were real gaps in the
  documentation, and the fix is not an entry.
- The Pi skill's **Change** set is currently wrong: it names `start|stop|restart|enable|disable`
  on "platform units" without excluding the two the allowlist deliberately refuses —
  `pi-sleep.service`, which would halt the board, and `platform-updates.service` per D2.
- `tests/test_install_allowlist.py`, `docs/MANUAL_STEPS.md` and the deploy tree change together
  under D5, and a promotion that carries the move needs the hand step run before it.
- Under D7, `install.sh` run over a non-interactive `ssh` completing proves every entry it
  called, with no `sudo -k` first. Run from a terminal that typed the password, it still
  proves nothing.
- Under D7, the attended upgrade asks for the password in each terminal the operator
  opens, where today it asks once per expiry.
- D7 changes `/etc/sudoers.d`, so it reaches the Pi only by the hand re-install in
  `docs/manual-steps/ssh-and-sudo.md`.

## Confirmation

- D7: `docs/manual-steps/ssh-and-sudo.md`, *1. The sudoers allowlist*, records the
  override and the measurement that holds it: `sudo -n true` over a non-interactive `ssh`
  refused right after a password typed in another session. `deploy/sudoers/README.md`
  says why the line is in the file.

## Alternatives considered

**Grant both entries #308 asked for.** Rejected: it would have set the precedent that an
attended command earns an entry whenever typing a password is tedious, which is the mechanism
by which this file would grow without bound. The cost of refusing is two documentation fixes.
→ reopened if a non-interactive caller ever needs either, which is exactly what D1 tests for.

**Leave the allowlist in `docs/MANUAL_STEPS.md` and accept the extraction.** Rejected: two
parsers of the same markdown fence is one more than the artifact deserves, and #165 is the
measured failure. → reopened if a file in `deploy/` turns out to be copied to the Pi stale more
often than the fence was extracted wrongly, which would mean the problem was never the storage.

**Generate the sudoers file from `install.sh` rather than checking it in.** Rejected: it would
be derived from the script it authorises, so a compromised or mistaken script would widen its
own grant and the test comparing the two would agree with itself. The comparison is only worth
something while the two are written independently. → reopened never on these terms.

**Narrow `BRIEFING_PROBE` to the paths the preflight asks about.** Rejected: the preflight asks
about paths computed from `$ROOT` and from the unit's `ExecStart`, so pinning them would pin the
checkout path and the entry-point set into sudoers, and every new console script would need the
file re-installed before the preflight could see it. `true` and `test` print nothing, which is
why free arguments are tolerable here and nowhere else. → reopened if either ever gains an
output mode.

**Keep `timestamp_type=global` and run `sudo -k` after each attended session.** Rejected:
it depends on a person remembering, and the window stays open to every session until they
do.
→ reopened never.

**`timestamp_type=ppid`.** Rejected: it behaves as `tty` within one shell and with no tty,
and re-asks only when `sudo` runs inside a script, a cost with no extra safety for the
attended routines. → reopened if a tty record is ever measured answering a session other
than the one it was typed in.

**`timestamp_timeout=0`.** Rejected: the operator would type the password for every
command of the attended upgrade, and D7 already closes the window to other sessions.
→ reopened if D7's measurement on the Pi fails.

**Set `timestamp_type=tty` for every user, not `michi` alone.** Rejected: `michi` is the
only member of `%sudo`, so the wider line changes nothing today and claims more than it
was measured for. → reopened when a second account gains a password `sudo` rule.

**Override it in a file of its own.** Rejected: a second hand-installed file needs its own
`visudo` check, hash and procedure, and `020_briefing-deploy` already has all three.
→ reopened if the allowlist file ever moves to automated installation and this line
should not.

D7 does not stop a process that can type into the operator's terminal — a terminal
multiplexer would let one. → reopened if `tmux`, `screen` or the like is installed on the
Pi.
