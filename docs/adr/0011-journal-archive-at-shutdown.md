# 11. The journal stays volatile and is archived at every orderly shutdown

- **Status:** Accepted
- **Date:** 2026-10-09
- **Issue:** #196
- **Supersedes:** nothing. Settles the open item ADR 0008 *Consequences* handed to #196.
- **Amended:** 2026-10-24 under #431, when the archive was first sized on the host.
  **D5's two numbers are measured, and both stand.** Thirteen boots held 128 MiB exactly,
  because journald preallocates a volatile journal file at 8 MiB and a boot costs one of
  them — two if it fills the first. The **count** is the limit that binds; the byte ceiling
  is a backstop.

## Context

The Pi's journal is volatile. `/usr/lib/systemd/journald.conf.d/40-rpi-volatile-storage.conf`, a
Raspberry Pi OS vendor drop-in, sets `Storage=volatile`. So the journal lives in
`/run/log/journal`, on tmpfs, and `journalctl --list-boots` lists exactly one boot. This was
measured on 2026-10-07 under #18. The log views of ADR 0005 lose their whole history at every
boot.

ADR 0008 makes this happen every night. A scheduled sleep is a halt and a cold boot, so on a power
schedule each morning starts with an empty journal. Whatever went wrong yesterday has left no
record.

The owner decided the question on 2026-10-08:

1. Do not make the journal persistent in general.
2. Store the logs before the Pi goes to sleep, so the next boot can read them.

The issue's first grooming asked two follow-ups. The owner answered "yes let it sleep when it
failes" to a failed archive not blocking the halt, and "do that too" to also covering ordinary
reboots.

## Decision

### D1 — `Storage=volatile` stays

Nothing in this repository writes `journald.conf` or a drop-in, and there is no manual step that
does. The SD card is not written to by journald continuously, which is what the vendor default is
protecting.

### D2 — A shutdown-time unit archives the journal, so the sleep enactor gains no step

`journal-archive.service` is `Type=oneshot` with `RemainAfterExit=yes` and no `ExecStart=`. It
starts at boot, does nothing, and stays active. Its work is in `ExecStop=`, and systemd runs that
on the way down for every orderly shutdown: the `systemctl halt` that `pi-sleep.service` issues
(ADR 0008 D1), a reboot, or a poweroff. Ordering it `After=systemd-journald.service
local-fs.target` means it stops **before** journald and the filesystems do.

So ADR 0008's enactor needs no change. The tick order in its D8 stays as written, and the enactor
does not know this unit exists.

The unit is `WantedBy=home-monitoring.target` but **not** `PartOf=` it. That is the one platform
unit with that exception, and `install.sh` and `tests/test_install_script.py` both enforce it.
`PartOf=` would make a `systemctl stop home-monitoring.target` stop this unit and archive at that
moment. The real shutdown that followed would then find the unit already inactive and archive
nothing. For the same reason `install.sh` **starts** it and never restarts it, because a restart
runs `ExecStop=` in the middle of a boot.

### D3 — The archive is journald's own files, copied after a rotate

`journalctl --sync` and then `journalctl --rotate` close the runtime journal into archived
`*@*.journal` files. Those files are copied into `layout(profile).journal / <boot-id>/`, which is
`/var/lib/home-platform-journal` in production. The copy goes to a `.partial` directory, each file
is fsynced, and then the directory is renamed into place. A boot ID therefore names either a
complete archive or nothing. A second archive of the same boot replaces the first.

They are read back with `journalctl --file=` and `--directory=`. Every field, priority and cursor
survives, so the log view's existing parser and paging work unchanged.

### D4 — A failed archive never blocks the shutdown

The archiver logs, returns, and the process exits `0`, whatever went wrong. `TimeoutStopSec=60`
bounds a hung copy. The failure is logged to the journal, which is lost with the boot. So to the
next boot a failed archive looks like **no archive for the previous boot**. Anything that reports
on the previous day has to say that case out loud rather than show an empty list.

### D5 — Retention is bounded by count and by size, as constants

The newest **14** boots are kept, then the oldest are dropped until the archive fits in
**256 MB**. The newest boot is always kept, even if it alone is over the ceiling.

> **Amended 2026-10-24 under #431.** Both numbers were placeholders, and the host has now
> been read: `archived 13 boots, 134217728 bytes`, which is 128 MiB exactly — ten boots of
> 8388608 bytes and three of 16777216. The quantum is journald's preallocated 8 MiB file
> rather than the volume logged, so 14 boots costs 112 MiB at one file each and 224 MiB at
> two, both inside the ceiling. **Neither constant changed**, and the ceiling engages only
> for a boot long enough to open a third file. → `docs/pi-history/journald.md`.

These are constants in `home_platform.journal.archive` and not `config.toml` keys. The
briefing agent parses `config.toml` with `extra="forbid"` at the root. A platform section there
would either fail the agent's `check-config` or make the agent know about platform settings, and
architecture rule 7 rules out the second.

### D6 — The archive is root-owned, setgid `systemd-journal`, and read the same way the live journal is

`install.sh` creates `/var/lib/home-platform-journal` as `root:systemd-journal 2750`. The unit
runs as root with `CapabilityBoundingSet=` empty, so it is the directory's owner but has no
permission override. That is why the archive is not under `/var/lib/briefing-agent`, which is
`briefing:briefing 750` and which an uncapable root cannot enter. It is also why the unit sets
`Group=briefing`, which it needs to enter `/srv/home_monitoring` and `/opt/uv/python` to start its
own entry point.

The setgid bit gives every copied file the group `systemd-journal`, at mode `0640`. That needs no
`chown`, and so no `CAP_CHOWN`. `platform-ui.service` already carries
`SupplementaryGroups=systemd-journal` to read `/run/log/journal`, and it reads the archive through
the same membership.

### D7 — The log view reads the archive, and says how far back it goes

When the archive holds at least one boot, the log view's page reads pass `--file=` for every
archived file and every runtime file, instead of `--boot`. journalctl interleaves them by time.
The live tail still follows `--boot`, because only the current boot is still being written. The
page states how many earlier boots it holds, and that a crash or a power cut leaves no archive.

`home_platform.journal` holds the record parser, `previous()` and `read()`. The UI and a later
consumer can both use them without either importing the other, per architecture rule 7. The
later consumer is the Pi-health signal that `docs/ROADMAP.md` defers to P6+.

## Consequences

**A crash, a kernel panic or a power cut still loses the boot.** Nothing runs on the way down, so
nothing can archive. That is accepted as the price of D1. The alternative that would cover it is
the first one rejected below.

**The SD card is written once per orderly shutdown**: one copy of the rotated journal, bounded by
D5. Measured volume per boot is still open, and so the D5 numbers are placeholders until a real
day's journal has been sized on the Pi.

> **Amended 2026-10-24 under #431.** It has been sized, and the per-boot volume is not a
> volume at all: 8 MiB, the preallocated file, or 16 for a boot that filled the first one.
> The numbers in D5 are no longer placeholders, and neither of them moved.

**`install.sh`, the sudoers allowlist and `docs/MANUAL_STEPS.md` change together again**, as they
did for ADR 0008. The allowlist gains one `install -d`, one unit install and six `systemctl` verbs
for `journal-archive.service`, and the Pi's sudoers file has to be reinstalled before the
promotion that carries this.

**It was not observed on the Pi when this ADR was accepted.** Two things are reasoned and not
measured. One is that `journalctl --sync` and `--rotate` work under `ProtectSystem=strict` with
`/run/systemd/journal` writable. The other is that `ExecStop=` runs before journald stops on a
`systemctl halt`. `docs/MANUAL_STEPS.md` carries the reboot that settles both.

## Alternatives considered

**`Storage=persistent` with `SystemMaxUse=` and `MaxRetentionSec=`.** It covers crashes and power
cuts too, and it needs no code. Rejected by the owner: it writes the SD card continuously, which is
exactly what the vendor default avoids. **Revisit if** the rootfs moves off the SD card, to an
NVMe or a USB SSD, where the write cost the default protects against is gone.

**An archive step inside the `pi-sleep.service` enactor**, between the alarm read-back and the
halt. It was the first design in #196's grooming. Rejected because it covers only the scheduled
halt, and a reboot is just as able to lose a day. It would also have put file copying in the one
root unit whose ordering ADR 0008 D3 and D8 argue for step by step.

**`journalctl -o export | systemd-journal-remote`.** That is the upstream tool for moving journals
between machines. Rejected because `systemd-journal-remote` is a package the Pi does not have, and
everything on the Pi has to come from `production` plus `docs/MANUAL_STEPS.md` (ADR 0004 D2).

**`journalctl -o json` into a text file.** Rejected: it loses the cursors the log view pages by, it
is larger than the native files, and every reader would need a second parser.

**`[journal_archive]` keys in `config.toml`.** Rejected under D5. **Revisit if** the platform gets
a settings file of its own, separate from the agent's.
