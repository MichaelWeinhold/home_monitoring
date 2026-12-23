# 11. The journal stays volatile, is snapshotted every four hours, and is archived at every orderly shutdown

- **Status:** Accepted
- **Date:** 2026-12-23
- **Issue:** #196; D8 under #708; rewritten under #808; D7 under #841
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

### D6 — The archive is root-owned, setgid `systemd-journal`, and read the same way the live journal is

`install.sh` creates `/var/lib/home-platform-journal` as `root:systemd-journal 2750`. The
unit runs as root with `CapabilityBoundingSet=` empty, so it is the directory's owner but
has no permission override. That is why the archive is under no unit's own state
directory, each of which is `750` to its unit's user, so an uncapable root cannot enter
one. It is also why the unit sets `Group=home-platform`, the group that owns the checkout
and `/opt/uv/python`, which it needs to start its own entry point.
→ `docs/ARCHITECTURE.md`, #498.

The setgid bit gives every copied file the group `systemd-journal`, at mode `0640`. That
needs no `chown`, and so no `CAP_CHOWN`. `platform-ui.service` already carries
`SupplementaryGroups=systemd-journal` to read `/run/log/journal`, and it reads the archive
through the same membership.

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

**D2 and D3 are observed on the Pi.** The 14 archives show that `journalctl --sync` and
`--rotate` work under the unit's confinement, and that `ExecStop=` runs before journald
stops, on reboots and on power-key poweroffs. Each landed within 0.6 s of the stop
beginning. #209's scheduled halt showed the same on 2026-10-09, and so did #797's on
2026-12-23, the first halt issued as `pi-sleep` under its polkit grant.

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
