# 11. The journal stays volatile, is snapshotted every four hours, and is archived at every orderly shutdown

- **Status:** Accepted
- **Date:** 2026-12-23
- **Issue:** #196; D8 under #708; rewritten under #808; D7 under #841; D6 under #867
- **Supersedes:** nothing. Settles the open item ADR 0008 *Consequences* handed to #196.

## Context

The Pi's journal is volatile.
`/usr/lib/systemd/journald.conf.d/40-rpi-volatile-storage.conf`, a Raspberry Pi OS vendor
drop-in, sets `Storage=volatile`. So the journal lives in `/run/log/journal`, on tmpfs,
and `journalctl --list-boots` lists exactly one boot. This was measured on 2026-10-07
under #18. The log views of ADR 0005 lose their whole history at every boot.

ADR 0008 makes this happen every night. A scheduled sleep is a halt and a cold boot, so on
a power schedule each morning starts with an empty journal. Whatever went wrong yesterday
has left no record.

The owner decided the question on 2026-10-08:

1. Do not make the journal persistent in general.
2. Store the logs before the Pi goes to sleep, so the next boot can read them.

The issue's first grooming asked two follow-ups. The owner answered "yes let it sleep when
it failes" to a failed archive not blocking the halt, and "do that too" to also covering
ordinary reboots.

### What the Pi showed, read 2026-12-16 between 11:00 and 11:07 CET

The preflight was 7/7 against `rp5`, with `/srv/home_monitoring` a clean `production`
checkout at `82c72ca`. Every reading below changed nothing.

- **The archive holds 14 boots, 2026-10-11 to 2026-11-01, and nothing since.** The boot
  ledger of ADR 0022 records the nine boots after the last archive as `power_loss`, each
  ended by the operator at the wall: "i cut the power without pressing the button on
  theses shut downs" (2026-12-15, on #578). So since 2026-11-01 no boot has kept its logs.
- **A day's journal holds about 12 MiB of data.** The longest archived boot, `5eb5bcc6`,
  ran 14.7 h and left three files of 3.7 to 4.0 MiB of data each. journald rotates a
  volatile file at about 4 MiB of data, and the file is 8 MiB because the rest is
  preallocated zeros.
- **The current boot wrote 1.5 MiB in its first ten minutes**, and the card took 2 to 4
  KiB/s of writes from everything else between minutes 10 and 16, read from
  `/sys/block/mmcblk0/stat`. That is 7 to 15 MiB an hour before any snapshot.
- **The shutdown archive is quick.** In each of the 14 archives, the last file landed 0.19
  to 0.59 s after systemd began stopping the unit, the three-file boots taking longest.
- **The card is 58 GB and 24 % used**, and is still the rootfs (`/dev/mmcblk0p2`).

The operator chose a snapshot every four hours on 2026-12-16, over one an hour, one every
fifteen minutes, and none.

### What part 8's walk asked, 2026-12-23

- **The operator asked for the description under `/logs`' heading to go**: the sentence
  that counted the earlier boots and said a boot ended at the wall keeps only its last
  snapshot. → #582, running list 19.
- **The boot history moves to its own page, `/boots`** (ADR 0022 D6), where each boot has
  a row of its own.

### What part 9's walk asked, 2026-12-23

The operator, answering #583 Stage 1's first question: "check if they need root if not
than dont give them root only what they need".

- **An empty bounding set does not contain uid 0.** A root unit with
  `CapabilityBoundingSet=` empty still starts a transient unit whose `CapEff` is
  `000001ffffffffff`, through systemd. So both journal units are root in effect. → ADR
  0038, *Context*; #583, running list 7.
- **`systemd-analyze security` rates both journal units 6.2 MEDIUM**, the worst of the
  platform units. → #583.
- **Two of the units' steps need root.** `journalctl --sync` and `journalctl --rotate` ask
  journald over `/run/systemd/journal/io.systemd.journal`, which is `root:root 0600` on
  the Pi. They are `SYNC` and `FLUSH` in `home_platform.journal.archive`, its only
  subprocess calls that need root.
- **Every other step reads or writes what a user can be granted.** The runtime journal
  files are `root:systemd-journal 0640`, with ACLs. The boot recorder reads `journalctl
  --boot`, `/proc` and `/run/systemd/timesync`, and `pi-sleep`'s intent through group
  `pi-sleep`. The archive and the ledger are written in a directory the unit owns.
- **The archive already on the Pi is root's**: 14 boot directories, the lock file and
  `boot-ledger.json`, under `/var/lib/home-platform-journal`, `root:systemd-journal 2750`.

## Decision

### D1 — `Storage=volatile` stays

Nothing in this repository writes `journald.conf` or a drop-in, and there is no manual
step that does. The SD card is not written to by journald continuously, which is what the
vendor default is protecting. What a boot that ends at the wall keeps is D8.

### D2 — A boot-and-shutdown unit archives the journal, so the sleep enactor gains no step

`journal-archive.service` is `Type=oneshot` with `RemainAfterExit=yes`. Its `ExecStart=`
is the boot write of ADR 0022 D3, which appends the boot's ledger row and archives
nothing. Its `ExecStop=` is the archive, and systemd runs that on the way down for every
orderly shutdown: the `systemctl halt` that `pi-sleep.service` issues as `pi-sleep`
under its polkit grant (ADR 0008 D1, ADR 0038 D2), a reboot, or a poweroff. Ordering it `After=systemd-journald.service local-fs.target` means
it stops **before** journald and the filesystems do.

So ADR 0008's enactor needs no change. The tick order in its D8 stays as written, and the
enactor does not know this unit exists.

The unit is `WantedBy=home-monitoring.target` but **not** `PartOf=` it. That is the one
platform unit with that exception, and `install.sh` and `tests/test_install_script.py`
both enforce it. `PartOf=` would make a `systemctl stop home-monitoring.target` stop this
unit and archive at that moment. The real shutdown that followed would then find the unit
already inactive and archive nothing. For the same reason `install.sh` **starts** it and
never restarts it, and the sudo allowlist grants neither `stop` nor `restart` of it,
because either runs `ExecStop=` in the middle of a boot.

### D3 — The archive is journald's own files, copied after a rotate

`journalctl --sync` and then `journalctl --rotate` close the runtime journal into archived
`*@*.journal` files. Those files are copied into `layout(profile).journal / <boot-id>/`,
which is `/var/lib/home-platform-journal` in production. The copy goes to a `.partial`
directory, each file is fsynced, and then the directory is renamed into place. A boot ID
therefore names either a complete archive or nothing. A second archive of the same boot
replaces the first, which is how the shutdown archive replaces a boot's last snapshot
(D8).

The copy writes only the 4 KiB blocks that hold data, and leaves the preallocated zeros as
holes. The file keeps its size, so journald, `journalctl` and D5 see it unchanged, and the
card takes about half of what a plain copy writes.

They are read back with `journalctl --file=` and `--directory=`. Every field, priority and
cursor survives, so the log view's existing parser and paging work unchanged.

### D4 — A failed archive never blocks the shutdown

The archiver logs, returns, and the process exits `0`, whatever went wrong.
`TimeoutStopSec=60` bounds a hung copy. The failure is logged to the journal, which is
lost with the boot. So to the next boot a failed archive looks like **no archive for the
previous boot**, or like its last snapshot. Anything that reports on the previous day has
to say that case out loud rather than show an empty list.

### D5 — Retention is the newest 14 boots, then 256 MB, as constants

The newest **14** boots are kept, then the oldest are dropped until the archive fits in
**256 MB**. The newest boot is always kept, even if it alone is over the ceiling.

**The count is the limit that binds, and the byte ceiling is a backstop.** journald
preallocates a volatile journal file at 8 MiB, so a boot costs 8 MiB of apparent size per
file whatever it logged: one file for a short boot, three for a 15-hour day. Fourteen
boots measured 218,103,808 bytes on 2026-12-16, and the ceiling engages only when long
boots are the norm.

These are constants in `home_platform.journal.archive` and not `config.toml` keys. The
briefing agent parses `config.toml` with `extra="forbid"` at the root. A platform section
there would either fail the agent's `check-config` or make the agent know about platform
settings, and architecture rule 7 rules out the second.

### D6 — The journal units run as the user `journal-archive`, and root only syncs and rotates

`journal-archive.service` and `journal-snapshot.service` take `User=journal-archive` and
`Group=journal-archive`. That is a `nologin` system user in `home-platform`, which lets it
enter the checkout and start its entry point. `install.sh` creates it the way it creates
every other unit user. Both units join `systemd-journal` by `SupplementaryGroups=` to read
`/run/log/journal`. `journal-archive.service` also joins `pi-sleep` to read the halt
intent (ADR 0038 D3). The snapshot writes no ledger record, so it joins nothing else.
After this, no platform unit runs as root.

**The two journald requests run as root, as fixed `+` lines in the units.** Only root may
open journald's control socket. These are the same kind of line ADR 0038 D2 uses to hand
`pi-sleep` its alarm: fixed commands that read no input, so they add root code but no root
decision. The archive's `ExecStop=` is four lines, in this order:

```ini
ExecStop=__ROOT__/.venv/bin/journal-archive shutdown
ExecStop=+/usr/bin/journalctl --sync
ExecStop=+/usr/bin/journalctl --rotate
ExecStop=__ROOT__/.venv/bin/journal-archive run
```

The snapshot's sync is one line ahead of its `ExecStart=`:

```ini
ExecStartPre=+/usr/bin/journalctl --sync
```

**A failed sync or rotate means no copy.** Neither root line carries `-`, and systemd
skips every line after one that fails. So the boot keeps its last snapshot, which is how
D4 already reads a failed archive. The ledger's shutdown record is its own first line, so
the ledger still says the boot ended in order when the copy is skipped (ADR 0022 D3).

**`home_platform.journal.archive` keeps the copy, the prune and the lock, and asks
journald for nothing.** The `Journald` port, the `Flush` protocol and the `SYNC` and
`FLUSH` commands go. `run` copies the rotated files of D3, and `snapshot` copies every
runtime file of D8. `journal-archive` gains a `shutdown` command for the ledger's record,
which `run` no longer writes. `/run/systemd/journal` leaves both units' `ReadWritePaths=`,
because a `+` line runs outside the unit's namespace.

**The rotate runs before the lock is taken, and needs no lock.** The lock keeps two copies
into the archive directory apart; it never guarded journald's files. journald rotates a
runtime file by itself once it holds about 4 MiB, with no lock of ours, so a copy already
takes the files as it finds them. At shutdown only one copy is left to run: the snapshot
is ordered `After=journal-archive.service`, so it stops first (D8).

**`install.sh` makes `/var/lib/home-platform-journal` `journal-archive:systemd-journal
2750`.** The unit's user owns the directory and writes in it with no capability. The
setgid bit gives every copied file group `systemd-journal`, at mode `0640`.
`platform-ui.service` and `platform-sentinel.service` read the archive through the
`systemd-journal` membership they read `/run/log/journal` with, so no reader changes.

**`install.sh` hands the existing archive to `journal-archive` once**: a `chown -R
journal-archive` of the directory while root still owns it, then the `install -d` above.
The 14 boots, the lock file and the ledger on the Pi are root's today. A `2750` directory
owned by root has been written by root alone, so the recursive `chown` walks nothing a
compromised unit placed there. Once `journal-archive` owns the directory, `install.sh`
only sets the directory's own owner and mode, and never walks the tree again.

### D7 — The log view reads the archive, and `/boots` says how far back it goes

When the archive holds at least one boot, the log view's page reads pass `--file=` for
every archived file and every runtime file, instead of `--boot`. journalctl interleaves
them by time. The live tail still follows `--boot`, because only the current boot is still
being written.

`/boots` (ADR 0022 D6) states how many earlier boots the archive holds, and marks on its
row each boot that kept only its last snapshot, or nothing. `/logs` carries no such
sentence. The boots are counted where they are listed, and a mark on each row says more
exactly than one sentence for all of them which boots have holes.

The running boot's own snapshot is left out of those reads. The runtime files already hold
every record it has, and reading both would show each one twice.

`home_platform.journal` holds the record parser, `previous()` and `read()`. The UI and a
later consumer can both use them without either importing the other, per architecture
rule 7. The later consumer is the Pi-health signal that `docs/ROADMAP.md` defers to P6+.

### D8 — The running journal is snapshotted to the card every four hours

A timer copies the current boot's journal into its `<boot-id>/` directory every four hours
while the Pi runs, so a boot cut at the wall keeps everything up to its last snapshot. The
operator ends most boots at the wall, and D2 alone keeps nothing of those.

- **It syncs and does not rotate.** `journalctl --sync`, then a copy of every runtime
  file, the online one included, by D3's staging, fsync, rename and block-sparse copy,
  then D5's prune. A rotate every four hours would add a preallocated 8 MiB file per
  snapshot to tmpfs and to the archive's apparent size.
- **One copy at a time.** The snapshot and the shutdown archive take the same lock on the
  archive directory, and the snapshot's unit stops before `journal-archive.service` does
  at shutdown.
- **A snapshot is not evidence of a shutdown.** Only `ExecStop=` makes an archive that
  says how a boot ended; a snapshot ends where the four hours did. ADR 0022 reads it that
  way.
- **A failed snapshot logs and waits for the next**, as D4 does for the archive.

Four hours bounds what a cut loses to the last four hours of a boot. The snapshot writes
at most the boot's journal data so far, which reached 11.6 MiB on the longest day
measured. Three snapshots in a 15-hour day are at most about 35 MiB, against 105 to 225
MiB that the card takes from everything else over the same hours. A year of that is about
12.5 GiB, a fifth of the card written once.

## Consequences

**A boot cut at the wall keeps its logs up to its last snapshot**, and loses at most four
hours. A boot shorter than four hours keeps nothing, and neither does a crash or a kernel
panic before the first snapshot. The alternative that would cover all of them is the first
one rejected below.

**The SD card is written every four hours and at every orderly shutdown**: by D8, at most
about 35 MiB a day, and by the shutdown archive, the boot's data once more, about 12 MiB
on a long day. That is about twice the 24 MiB the plain shutdown copy wrote alone on such
a day.

**The archive is the boot's last snapshot more often than its shutdown copy.** The log
view, the boot ledger and the sentinel read both kinds the same way, so each has to know a
snapshot says nothing about how the boot ended. D7 and D8 say so here; ADR 0022 says it
for the ledger.

**A new timer and its service ship, so `install.sh`, the sudoers allowlist and
`docs/MANUAL_STEPS.md` change together**, as they did for ADR 0008 and for this unit. The
Pi's sudoers file has to be reinstalled before the promotion that carries D8.

**D2 and D3 are observed on the Pi.** The 14 archives show that `ExecStop=` runs before
journald stops, on reboots and on power-key poweroffs. Each landed within 0.6 s of the
stop beginning. #209's scheduled halt showed the same on 2026-10-09, and so did #797's on
2026-12-23, the first halt issued as `pi-sleep` under its polkit grant. All of them ran
the sync and the rotate as root from inside the archiver.

**D6 makes a compromised journal unit cost the archive, not the host.** It can read the
system journal and the halt intent, and replace or delete every archived boot and the
ledger. It can no longer reach the credstore or start a unit.

**D6 runs root code on every shutdown and every snapshot**: three `+` lines that take no
input. A wrong line fails only at a shutdown or a snapshot, which D4 and D8 log and
survive.

**D6 adds a user, so `install.sh` and the sudoers allowlist change together**, and the
Pi's sudoers file has to be reinstalled by hand before the promotion that carries it.

**D6 is not yet observed.** Three points are reasoned from the modes on the Pi and from
`systemd.service(5)`: that `systemd-journal` reads every runtime file, that a failed `+`
line skips the copy after it, and that the recursive `chown` leaves the archive readable
to `platform-ui`. The follow-up that builds it, #888, reads the first and the third on the
Pi, and the second on a VM, before it merges.

**D8 is not yet observed.** Two points are reasoned: that `journalctl --file=` reads a
copy of the online file up to its last whole entry, and that a block-sparse copy is
accepted as journald's own. The follow-up that builds it reads both on the Pi before it
merges.

## Alternatives considered

**`Storage=persistent` with `SystemMaxUse=` and `MaxRetentionSec=`.** It covers crashes
and power cuts too, and it needs no code. Rejected by the owner: it writes the SD card
continuously, which is exactly what the vendor default avoids. **Revisit if** the rootfs
moves off the SD card, to an NVMe or a USB SSD, where the write cost the default protects
against is gone.

**No snapshot: press the power key before the wall switch.** It costs nothing, and D2
already archives every boot ended that way. Rejected by the operator on 2026-12-16: nine
boots in a row ended at the wall, so the habit does not hold. **Revisit if** the Pi is
switched off only by its key or by the sleep schedule for a month, as the boot ledger
shows it.

**A snapshot every hour, or every fifteen minutes.** Each loses less to a cut: one hour,
or a quarter of one. Rejected by the operator for four hours, which writes a quarter as
often as hourly and a sixteenth as often as every fifteen minutes. **Revisit if** a fault is lost because it fell inside the four hours before
a cut.

**A snapshot with a rotate.** It copies closed files only, as D3 does. Rejected under D8:
each rotate adds a preallocated 8 MiB file to tmpfs and to the archive. **Revisit if** a
copy of the online file proves unreadable on the Pi.

**An archive step inside the `pi-sleep.service` enactor**, between the alarm read-back and
the halt. It was the first design in #196's grooming. Rejected because it covers only the
scheduled halt, and a reboot is just as able to lose a day. It would also have put file
copying in the enactor whose ordering ADR 0008 D3 and D8 argue for step by step, and
given `pi-sleep` write access to the archive, which ADR 0038 D3 keeps from it.

**`journalctl -o export | systemd-journal-remote`.** That is the upstream tool for moving
journals between machines. Rejected because `systemd-journal-remote` is a package the Pi
does not have, and everything on the Pi has to come from `production` plus
`docs/MANUAL_STEPS.md` (ADR 0004 D2).

**`journalctl -o json` into a text file.** Rejected: it loses the cursors the log view
pages by, it is larger than the native files, and every reader would need a second parser.

**`[journal_archive]` keys in `config.toml`.** Rejected under D5. **Revisit if** the
platform gets a settings file of its own, separate from the agent's.

**Keep both journal units root, with `CapabilityBoundingSet=` empty.** Rejected under D6:
ADR 0038 measured that such a root still starts a fully privileged unit through systemd,
so the empty set contains nothing. **Revisit:** never.

**A `-` on the two root lines, so `run` copies whatever is there.** It would run the copy
after a failed rotate, when only the files journald rotated by itself are closed. Those
would replace a last snapshot that also held the online file, so the archive would lose
more than it kept. **Revisit if** `run` can tell whether the rotate before it happened.

**A snapshot with no sync, and so no root at all.** The sync is what makes journald write
out every message it took before the snapshot started, and D8's reasoned read of the
online file assumes it. **Revisit if** the Pi shows a copy taken without the sync holds
everything up to its start.

**`StateDirectory=home-platform-journal`**, which would `chown` the existing archive by
itself. systemd gives a state directory the unit's own group, so either the archive leaves
`systemd-journal` and the UI and the sentinel lose it, or `systemd-journal` becomes the
unit's primary group against ADR 0024 D5. **Revisit if** the archive's readers join group
`journal-archive` instead.

**A `chown -R` of the archive on every install.** Root would then walk a tree the unit's
user writes, on every deploy, so a compromised unit could arrange what root changes.
**Revisit:** never.

**A separate root oneshot that syncs and rotates before the archive stops.** It is a
third unit, with its own ordering at shutdown, for two commands the `+` lines run in
place. **Revisit if** a `+` line stops being allowed in `ExecStop=`.

**`DynamicUser=`.** The archive outlives every boot, and `install.sh`, the sudoers
allowlist and the preflight name the user, as ADR 0038 found for `pi-sleep`. **Revisit
if** the archive moves off the Pi.
