# `020_briefing-deploy`

Why each entry of this file is there, and which of its properties are deliberate. What is
installed on the Pi, and how, is `docs/manual-steps/ssh-and-sudo.md`, *1. The sudoers allowlist*. Moved
from there under #549. → kit ADR 0004, D2.

## Why each entry is there

Under ADR 0018 D1 — a tracked non-interactive caller, the Pi skill's **Change** set, or an
ADR's open measurement. An entry citing none of the three comes off, and **an attended command is not a reason**: a password prompt at the board is correct.

| Entry | Source |
|---|---|
| `BRIEFING_USER`, `BRIEFING_REPAIR`, `BRIEFING_DIRS`, `BRIEFING_PYTHON`, `BRIEFING_UNIT`, `BRIEFING_POLKIT` | `install.sh` |
| `BRIEFING_CTL` — `daemon-reload`, `reenable`, `start`, `restart` | `install.sh` |
| `BRIEFING_CTL` — `enable`, `disable`, `stop` | the **Change** set; `install.sh` calls none of the three |
| `BRIEFING_CTL` — `journal-archive.service` | `install.sh` reenables and starts it; the **Change** set starts, enables and disables it, and never stops or restarts it |
| `BRIEFING_PROBE` | the preflight's checks 5 and 6 |
| `BRIEFING_BROKER` | `install.sh`: the broker ACL with a reload, and its systemd drop-in and its log destination with a restart, each only when `install -C -v` reports a copy. ADR 0032 D5; #629, #630 |

`BRIEFING_USER` and `BRIEFING_REPAIR` are there because `install.sh` creates the unit users
and repairs the checkout itself rather than asking a person to — #95 and #101, and ADR
0004 D2's amendment for why that is the resolution and not a widening. `BRIEFING_REPAIR` runs on
**every** install after #101, so it is not an optional entry.

## Deliberate, and kept that way

- **`Defaults:michi timestamp_type=tty` keys a typed password to its terminal.** It
  overrides `010_global-tty`'s `timestamp_type=global` for `michi`, so an agent's
  non-interactive `ssh rp5 sudo -n …` never inherits a password typed elsewhere. It lives
  here because `020` sorts after `010`, and no `NOPASSWD` entry reads a timestamp.
  → ADR 0018 D7.
- **The paths are the ones `secure_path` resolves**: `/usr/bin/install`, `/usr/bin/systemctl`.
- **`BRIEFING_PROBE` takes no argument restriction**, runs as each unit user, changes nothing.
  It is how `install.sh` and the preflight ask what a unit user may reach, so it survives
  any narrowing, or checks 5 and 6 become unaskable. → ADR 0004 D2.
- **No wildcard on a `systemctl` verb or a unit name**, because `systemctl edit` opens an
  editor as root. `reenable` moves a unit between targets, which `enable` cannot.
  → #60, ADR 0018 D1.
- **`BRIEFING_UNIT` installs from `~/.cache/briefing-agent-deploy`**, mode 700, never from
  `/tmp`, so no other account can swap a staged unit before root installs it.
- **No `tee` and no power-off verb is granted**, to root or to any unit user. `pi-sleep`
  writes `wakealarm` through its own unit, and `tests/test_install_allowlist.py` asserts
  both. → ADR 0008 D9.
- **A timer carries the verbs and the service it triggers carries none**: `pi-wifi.timer`,
  `platform-updates.timer` and `journal-snapshot.timer`. Nothing non-interactive starts
  `platform-updates.service`, ADR 0018 D2. The by-hand runs are in
  `docs/manual-steps/ssh-and-sudo.md`.
- **`pi-sleep.service` has `reenable` and `restart` only**, the two `install.sh` uses.
  Inside an open window its first tick halts the board, so no other verb reaches it.
  → ADR 0008 D9.
- **`journal-archive.service` has no `stop` and no `restart`.** Its `ExecStop=` is the
  archive, so either one archives in the middle of a boot. `install.sh` reenables and starts
  it, and a start of a running unit does nothing. → ADR 0011 D2; #710.
- **`BRIEFING_BROKER` grants `reload` and `restart` on `mosquitto.service`, never `stop`.**
  `SIGHUP` rereads the ACL without dropping a client. The drop-in and `log.conf` take effect
  only on a restart, which drops every client until `install.sh` restarts the units right after it.
  `-C` makes an unchanged file a no-op, so a deploy reloads or restarts the broker only when
  that file moved.
- **`BRIEFING_DIRS` grants `chown -R` of the journal archive to `journal-archive`.**
  `install.sh` runs it only while root still owns the directory, so the walk crosses
  nothing a unit placed there. → ADR 0011 D6.
- **`BRIEFING_REPAIR` names `/srv/home_monitoring` literally**, so moving the deployment
  checkout means editing that file too.
