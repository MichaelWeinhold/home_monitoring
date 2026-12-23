# 22. Every boot gets a reason, resolved at the next boot and recorded where the journal cannot reach

- **Status:** Proposed
- **Date:** 2026-12-23
- **Issue:** #450; D10 and the rewrite under #709; D6 under #841
- **Supersedes:** nothing. It settles the open item ADR 0021 D5 hands to this issue — a gap in
  the metrics series is labelled "the Pi was off" and nothing more until a ledger exists — and
  it answers the sentence ADR 0011 D4 leaves open: *"anything that reports on the previous day
  has to say that case out loud rather than show an empty list."* This decides what it says.

## Context

#450 asks for a boot ledger, so that a nightly halt is told apart from a power cut. Today a
new boot id appears in `/var/lib/home-platform-journal` and nothing anywhere says why the
previous one ended.

### What exists

`journal-archive.service` copies the rotated volatile journal into
`layout(profile).journal / <boot-id>/` at every orderly shutdown (ADR 0011 D2, D3), and a
timer copies the running boot's journal into the same directory every four hours (ADR 0011
D8). `home_platform.journal.archive.boots` enumerates those directories, `sources()` turns
them into the `--file=` arguments the log view already pages through, and `Retention`
keeps 14 boots and 256 MB. `pi-sleep` logs `{"event": "halting until the window ends",
"wakes": …}` immediately before it calls `halt`. Before this ADR, nothing read any of that
as a history of boots.

### The issue's premise is half right, and the half that is wrong changes the design

#450 says the board "is halted every night, so *the Pi restarted* is the ordinary case". On this
host that is the intent of ADR 0008 and not what the archive shows. Of the 14 archived boots —
2026-10-09 to 2026-10-24, the whole archive — **exactly one** ended in a scheduled halt, and
that one was #209's end-to-end test. Nine ended with the power key, four with a `reboot`. The
enactor reports `outside every sleep window` on every tick, which an absent schedule and a
schedule whose window is elsewhere both produce (ADR 0008 D10, one level down).

So the ordinary case here is **the operator switching the board off, usually at the wall as
well**, and the ledger's first job is to keep that quiet while still naming the exception.

### What the host says, read 2026-10-26 between 09:34 and 14:10 CET

The preflight was 7/7 beforehand against `rp5`, with `/srv/home_monitoring` a clean
`production` checkout at `080a958`. Every reading below changes nothing.

Each archived boot's **true start** is the last record's `__REALTIME_TIMESTAMP` minus its
`__MONOTONIC_TIMESTAMP`; its **end** is that realtime; its **uptime** is that monotonic. The
route is the `MESSAGE_ID` of logind's shutdown line.

| boot | true start | end | up | gap before | route |
|---|---|---|---|---|---|
| `0a80544c` | 10-09 10:40:08 | 10-09 11:28:16 | 0.8 h | — | reboot |
| `30be78b3` | 10-09 11:28:41 | 10-09 11:58:50 | 0.5 h | 0.01 h | power key ×2 |
| `ff9113e0` | 10-09 20:02:26 | 10-09 20:40:00 | 0.63 h | 8.06 h | **pi-sleep intent**, then halt |
| `809bb14f` | 10-09 20:47:13 | 10-10 00:26:47 | 3.66 h | 0.12 h | reboot |
| `633b2348` | 10-10 00:27:02 | 10-10 00:39:10 | 0.2 h | 0.00 h | reboot |
| `453654a6` | 10-10 00:39:38 | 10-10 00:56:20 | 0.28 h | 0.01 h | power key |
| `998e0d45` | 10-10 11:33:32 | 10-10 21:01:09 | 9.46 h | 10.62 h | power key |
| `38a954f9` | 10-11 12:33:50 | 10-11 13:57:02 | 1.39 h | 15.54 h | power key |
| `c4bb9615` | 10-11 22:19:09 | 10-11 23:03:21 | 0.74 h | 8.37 h | power key |
| `1be51afe` | 10-12 11:40:31 | 10-12 11:57:01 | 0.28 h | 12.62 h | power key |
| `324f91ee` | 10-12 11:57:45 | 10-12 18:22:00 | 6.4 h | 0.01 h | power key |
| `dae867b5` | 10-21 21:18:19 | 10-22 14:59:45 | 17.69 h | 218.94 h | reboot |
| `b586e04f` | 10-22 15:00:08 | 10-22 16:40:58 | 1.68 h | 0.01 h | power key |
| `7ef8c842` | 10-24 10:01:25 | 10-24 23:04:05 | 13.04 h | 41.34 h | power key |

Seven facts come out of that table and the boots' own first records, and the decision is mostly
them.

**1. Every archived boot carries a route marker, and there are two ids.** logind writes *"The
system will halt now!"*, *"… reboot now!"* and *"… power off now!"* under
`MESSAGE_ID=9e7066279dc8403da79ce4b1a69064b2`, and *"Power key pressed short."* under
`b72ea4a2881545a0b50e200e55b9b071`. Both are measured on this host, not quoted from
`sd-messages.h`. The scheduled halt also carries `pi-sleep`'s own JSON line, exactly as
`.claude/skills/using-the-raspberry-pi/SKILL.md` promises.

**2. The RTC tells a power cut from a halt, and it is right 14 times out of 14.** With no backup
cell fitted, the kernel logs one of two lines at every boot:

```
rpi-rtc …: setting system clock to 1970-01-01T00:00:13 UTC (13)     the mains were off
rpi-rtc …: setting system clock to 2026-10-22T13:00:08 UTC (179…)   the 3V3 rail held
```

Nine boots read the epoch and five read the correct date, and the split is not the length of the
gap: `324f91ee` came back after **0.01 h** with the epoch (switched off and on at the wall),
while `809bb14f` came back after **0.12 h** with the clock intact — that is the RTC wake of
ADR 0008, which is why the correct date is there. ADR 0008 drew this line from two
observations; it now has fourteen.

**3. The journal's `first_entry` is not a boot time, and it is wrong by the whole outage.** When
the RTC reads the epoch, systemd advances the clock to the mtime of
`/var/lib/systemd/timesync/clock`, so every record until NTP answers is stamped in the past.
The live boot's `--list-boots` reports a first entry of **2026-10-24 22:59:43** for a boot that
started **2026-10-26 08:31:25** — out by 33 h 32 min. `dae867b5` is out by 218.94 h. Realtime
minus monotonic agreed with `date` minus `/proc/uptime` to under a second, on two readings
4.6 hours apart.

**4. That same skew dates the previous boot's death.** The anchor systemd names in *"System time
advanced to timestamp on /var/lib/systemd/timesync/clock: …"* is the last time the previous boot
saved its clock. Against the nine predecessors whose end is known exactly, it lags that end by
**0 to 5.2 minutes** (twice it is 3 s *later*, because timesyncd saves as it stops). So a boot
with no archive at all still has its death dated to within about five minutes, by the boot that
follows it.

The line appears **only when the RTC read the epoch** — 9 boots of 9 — and is absent from all
five boots whose RTC held, because systemd advances the clock only when the RTC is behind the
file. So the bound exists exactly where the mains went, and not where the board reset with power
on.

**5. Deriving is cheap, and that is not what decides this.** One `journalctl` call with 18
`--file=` arguments lists all 14 boots with their first and last entry in **143 ms**. Reading
the last 400 records of each of the 14 directories separately — enough for the route marker and
the realtime/monotonic pair — takes **0.31 s** for all of them.

**6. A hung host resets itself within a minute.** `systemctl show` reports
`RuntimeWatchdogUSec=1min` and `RebootWatchdogUSec=2min`, and the kernel logs *"Watchdog running
with a hardware timeout of 1min"* at every boot. So the hardware watchdog is already armed,
before #449 adds anything per unit.

**7. A panic leaves nothing to read.** `/sys/fs/pstore` is root-only and
`ls` on it is refused to the operator; nothing is configured to write it.
`/sys/class/watchdog/watchdog0/bootstatus` exists, is `0444 root:root`, and reads `0` on this
boot — which is equally consistent with "not a watchdog reset" and "the `bcm2835_wdt` driver
never fills it in", and only a real watchdog reset will tell those apart.

### Who may write where, asked of the kernel

| Path | Owner and mode | Consequence |
|---|---|---|
| `layout(profile).state(unit)`, one per unit by its `StateDirectory=` | the unit's own user, `0750` | `journal-archive.service` and `pi-sleep.service` are **root with `CapabilityBoundingSet=` empty** and `Group=home-platform`, so they are neither owner nor group of any unit's directory and **may not create a file in one** |
| `layout(profile).journal` = `/var/lib/home-platform-journal` | `root:systemd-journal 2750` | both root units write it as its owner; the setgid bit groups new files `systemd-journal`; `platform-ui.service` and `platform-sentinel.service` read it through `SupplementaryGroups=systemd-journal`, which no other unit holds |

On 2026-10-26, before the state directories were split per unit, `sudo -n -u briefing test
-w /var/lib/briefing-agent` answered yes and `-r /var/lib/home-platform-journal` answered
no, as ADR 0011 D6 intends.

### What the host says, read 2026-12-15

The preflight was 7/7, `production` at `82c72ca`, and every reading was read-only.
→ #578, Stages 1 to 3.

- **The boot write runs before the clock is right.** `journal-archive.service`'s
  `ExecStart=` ran from 7.3 to 9.2 s of monotonic time, and NTP synchronised at 36.5 s; on
  earlier boots, 36 to 46 s. So `started` is `null` on every row the boot write opens: 9
  of 9 unarchived rows.
- **No `POWER_LOSS` warning has said how long the Pi was off.** Eight were sent from
  2026-11-01 to 2026-11-17, each saying the time off was not known, because the running
  row's `started` was `null`.
- **All eight were the operator.** They switched the Pi off at the wall without pressing
  the power key, confirmed on 2026-12-15. Nothing in the evidence of *Context* 2 tells
  that from an outage.
- **No archive since 2026-11-01.** Nine boots in a row ended at the wall, and ADR 0011
  D8's snapshot is the answer to that. Each snapshot lands in the same `<boot-id>/`
  directory a shutdown archive would.
- **`recorder.resolve` reads any `<boot-id>/` directory as a shutdown archive.** It takes
  the tail's last record as an exact end, ahead of the anchor. With a snapshot, a wall-cut
  boot would end up to four hours early, and nothing would say so.

### What part 8's walk found, 2026-12-23

→ #582, Stage 2 and running list 22.

- **The Boots section put fifteen rows above the log table on every `/logs` load**, ahead
  of the readings strip and the filters. That was the main reason the table did not fill
  the page.
- **The operator asked for the boots on a page of their own**, with routing that makes
  sense, and chose the sidebar entry `Boots` at `/boots` on 2026-12-23.

### The one real incident, as the ledger would have read it

2026-10-09: the board lost all networking at about 10:21 and was recovered at 10:40:08. There is
no archive for the boot that wedged — #248 says so, and marks it as the incident the archive misses. The boot that followed, `0a80544c`, reads
`setting system clock to 1970-01-01T00:00:13` and an anchor of **10:31:28**. So: no archive, the
mains went, and the wedged boot was still alive at 10:31:28 — ten minutes *after* it stopped
answering the network, which is more than the incident record itself could establish.

## Decision

D1 answers #450's question 1, D2 and D3 answer 2, D4 answers 3, D5 answers 4, D6 answers
5, D7 answers 6, D8 answers 7 and D9 answers 8. D10 answers #709: how a snapshot is read.

### D1 — Eight reasons, each with the evidence that establishes it and the false positive it risks

`Reason` in `home_platform.boots`, resolved for a boot by the boot that follows it:

| Reason | Established by | False positive it risks |
|---|---|---|
| `SCHEDULED_HALT` | the enactor's own ledger record naming the wake time | the intent is recorded and the halt then does not happen. D3 withdraws it: a record whose boot id is still the running one is stale, and the next boot deletes it |
| `ORDERLY` | a shutdown record from `journal-archive`'s `ExecStop=`, or failing that an archive whose tail carries one of the two route ids in *Context* 1. The route — halt, reboot, poweroff, power key — is kept beside it | an operator `systemctl halt` inside a sleep window reads as `ORDERLY` rather than `SCHEDULED_HALT` when the enactor wrote nothing. That is the correct answer: the enactor did not do it |
| `MAINS_OFF_AFTER_SHUTDOWN` | an orderly ending **and** the epoch RTC line at the next boot | none worth naming, and it is the common case: 8 of the 14 boots above. It is a reason of its own precisely so it never alerts |
| `POWER_LOSS` | **no** orderly ending and the epoch RTC line at the next boot | the operator switching off at the wall reads the same as an outage: 8 of 8 so far, which is why D7 leaves its alert off. Fitting the RTC backup cell removes the signal and this reason degrades to `UNEXPLAINED`. An orderly shutdown whose record *and* archive both failed, followed by the mains going, also reads as `POWER_LOSS`; D3 makes that two independent failures rather than one |
| `CRASH_OR_RESET` | no orderly ending, and the RTC kept correct time, so the board reset with the 3V3 rail live | a kernel panic, the watchdog's 1-minute reset, a thermal trip at 110 °C and a wedge the operator reset with power held are **not told apart**. *Context* 7 is why, and *Alternatives* names what would separate them |
| `UNEXPLAINED` | an ending with no record, no archive and no readable clock evidence | it is the bucket, so it has none. It never alerts (D7) |
| `FIRST_BOOT` | no predecessor in the ledger at all | it is not an exception and must not read as one, or the deploy that installs the ledger reports a fault |
| `RUNNING` | the row for the boot that is up now | — |

A kernel panic, a thermal shutdown and a watchdog reset are all `CRASH_OR_RESET`, and the page
says so in those words rather than guessing between them. Naming three reasons the evidence
cannot support is how a ledger starts lying.

### D2 — The reason is derived **once**, at the next boot, and the result is recorded

Both halves of the issue's question 2 are wrong on their own. Recording at shutdown cannot
cover the case that matters — nothing runs on the way down (ADR 0011 D4, *Consequences*). But
deriving on every page load is worse than it looks, and not because it is slow: at 143 ms and
0.31 s (*Context* 5) cost decides nothing. It is that **the evidence expires**. The archive is
pruned at 14 boots, and the clock evidence for boot *N* lives in boot *N*'s own volatile journal,
which the next unarchived shutdown destroys.

So the rule is: **record what only the moment knows, derive the rest while it is still there,
and record that too.** Three writes, and no reader derives anything about a past boot:

1. **At shutdown**, `journal-archive`'s `ExecStop=` appends a shutdown record *before* it
   flushes and copies — orderly, at this time — and marks it archived afterwards. A failed
   archive then reads as "orderly, logs lost" instead of as a power cut, which is the
   ambiguity ADR 0011 D4 hands over.
2. **Before a scheduled halt**, the enactor appends its intent with the wake time.
3. **At boot**, the first write resolves the previous boot's row — reason, route, end,
   uptime, from the evidence of D1 — and opens a row for this boot with its own clock
   evidence. It records the start only if the clock is already synchronised, which on this
   host it never is (*Context*, 2026-12-15).

A row, once resolved, is never recomputed. Pruning a boot's logs cannot change a reason, and a
reason outlives the logs it describes (D8).

**The running boot's start is the one thing a reader computes.** It is the time now minus
the uptime, once the clock is synchronised. It cannot expire while the boot runs, which is
the only reason D2 records anything. The sentinel computes it for its alert (D7), and
`/boots` for the running row (D6). The ledger records it at the first root write that
has it:

- the shutdown record, whose `ExecStop=` finds the clock synchronised on any boot that
  reached NTP;
- failing that, at the next boot, from the last record of the boot's shutdown archive or
  of its last snapshot (D10), as realtime minus monotonic;
- failing both, never. A boot cut at the wall before its first snapshot keeps no start,
  and its row says the start is not known.

### D3 — The writers are the two root units that already exist, and no new unit ships

`journal-archive.service` gains an `ExecStart=`, which is the boot-side write, and keeps
its `ExecStop=`, which gains the shutdown record. `pi-sleep.service` gains the intent
write and `ReadWritePaths=__JOURNAL_DIR__`. Both already run as root, both set
`Group=home-platform`, and the first already has `ReadWritePaths=__JOURNAL_DIR__`. ADR
0011 D8's snapshot unit writes no ledger record: what a snapshot says, the next boot reads
from it (D10).

- ADR 0011 D2 gives `journal-archive.service` no `ExecStart=` so that nothing archives at the
  wrong moment. An `ExecStart=` that appends one line does not archive, and `install.sh` starts
  the unit once at install, where a boot row keyed by the boot id is idempotent. The prohibition
  on **restarting** it stands untouched, for the reason D2 of that ADR gives.
- The intent write goes **after** the alarm read-back and immediately before `host.halt()`, so
  the ordering ADR 0008 D3 argues for step by step is unchanged and nothing is recorded about a
  halt that was refused. A halt that is *armed* and then fails still leaves a stale record, and
  D1 withdraws it at the next boot.
- A failed ledger write never blocks a shutdown or a halt. It logs and returns, exactly as
  ADR 0011 D4 requires of the archive.

**No new unit, and therefore no new sudoers line, no new `install.sh` branch and no
`docs/MANUAL_STEPS.md` step.** The allowlist pins argument vectors per unit file name, and both
file names are already in it; `install -d -o root -g systemd-journal -m 2750
/var/lib/home-platform-journal` is already there too. That is the whole difference in cost
between this and ADR 0021 D10, and it is the reason a new unit is rejected below.

### D4 — `UNEXPLAINED` is an answer, and nothing is ever inferred from a clock

Architecture rule 8 forbids a plausible default, and this is where the temptation is. The page
prints the reason **and the evidence that was missing** — "no shutdown record, no archive, and
the clock evidence for that boot is gone" — so `UNEXPLAINED` is visibly a different sentence
from `POWER_LOSS` rather than a softer wording of it.

Two inferences are specifically out, both for ADR 0021 D5's reason. The ledger does not read
`sleep-schedule.json` to call a past gap planned, because that reads today's window onto
yesterday's boot. And it does not read the length of a gap as evidence of anything: `324f91ee`
lost its mains in 0.01 h and `809bb14f` kept them across 0.12 h.

### D5 — Uptime and the gap are exact after a shutdown, and an upper or lower bound, stated as one, after a cut

- **Start** is realtime minus monotonic, from a record written after the clock was
  corrected. **Never `first_entry`**, which was out by 33 h 32 min on the live boot and by
  218.94 h on `dae867b5`. D2 says who records it.
- **The end is exact after a shutdown**: the last record of the shutdown archive, else the
  shutdown record's time. **Uptime** is then the monotonic timestamp of that moment — `up`
  in the *Context* table.
- **The end is a lower bound after a cut**: the later of the anchor the next boot logs,
  which ran 0 to 5.2 minutes behind the real end across nine observations, and the last
  record of the boot's last snapshot (D10), up to four hours behind it. The row names
  which one it used. Uptime is then that end minus the start, a lower bound too, and reads
  *"up for at least"*.
- **The gap** is this boot's start minus the previous boot's end. After a shutdown it is
  exact — *"off for 33 h 27 min"*.
- **After a cut, the gap is an upper bound, and it is stated as one**, since the end it
  starts from is early. The row reads *"off for at most 9 h 12 min — last alive 22:59:41,
  give or take a few minutes"*, and it says that rather than a single number, because a
  single number there would be a guess with four decimal places.

The ledger does not read `metrics.db`, and the series is **not** the better bound where
the anchor exists: ADR 0021 D4 commits every fifteen samples and so loses up to fifteen
minutes at a power cut, against the anchor's measured 0 to 5.2. Where the series earns its
place is a board that reset with the mains on, where the RTC held, systemd logged no
anchor, and the last snapshot may be four hours old. So `/boots` takes the
**latest** of the ledger's bound and the series' last committed sample, and names which
one it used; the ledger depends on neither.

### D6 — The boot history is its own page, `/boots`, and each boot links into `/logs`

`/boots` shows one row per boot: the reason, when it started, how long it was up, the gap
before it, and a link to `/logs?since=…&until=…` for that boot's own span. The link needs
no new `Filter` field, because a row carries an exact start and end and `since`/`until`
already exist. The page also states how far back the archive goes (ADR 0011 D7).

Boots and log rows are two subjects, and the link joins them. A boot row is a fact the
ledger resolved once, a reason, an uptime and a gap, and it outlives the logs it describes
(D8). A log row is the journal's. So each has its own address, and `/logs` keeps the
page for its table. ADR 0021 D8's case is the other one: the sparklines are the same
readings as the gauges, and a second page would split one subject in two.

`/monitor` takes the reason for a series gap from the ledger, which is what ADR 0021 D5
promises.

### D7 — A power loss and a crash or reset each alert once, under a switch of its own, and the power loss starts off

Two rules in `home_platform.notify.rules`, so `/config/notifications` shows a switch for
each (ADR 0015 D3):

| Rule | Value | Label | Reason | Default |
|---|---|---|---|---|
| `Rule.BOOT_UNEXPECTED` | `boot_unexpected` | *"The Pi came back from a crash or reset"* | `CRASH_OR_RESET` | on |
| `Rule.BOOT_POWER_LOSS` | `boot_power_loss` | *"The Pi came back from a power loss"* | `POWER_LOSS` | off |

**A power loss starts off because the operator is the usual cause.** All eight
`POWER_LOSS` warnings sent were the operator at the wall (*Context*, 2026-12-15), which is
the "alert on every boot" this ADR rejects. The operator chose this split on 2026-12-16.
`Rules.allowed`'s default leaves `boot_power_loss` out, and a rules file already on the Pi
lists only the rules it allows, so the new switch starts off there too. The existing value
keeps its name, so a rules file needs no migration.

Each is a `Notification` at `warning` on `home/notify/sentinel`, the sentinel's own alert
topic, as ADR 0013 D1 and ADR 0021 D6 use theirs. `bus/contracts.py` gains nothing.

**The alert waits for the clock, so it can say how long the Pi was off.** The sentinel
computes the running boot's start by D2 once the clock is synchronised, and words the time
off by D5. After 15 minutes without a synchronised clock it sends anyway, saying the time
off is not known. NTP answered at 36 to 46 s on every boot read, so the wait costs well
under a minute.

**The sentinel sends it.** It is already long-running, already holds `systemd-journal` so it can
read the ledger, already re-reads the rules file on its tick, and already publishes
notifications. The boot-side writer is a root oneshot with no broker, no `.env` and no business
growing one. This is also ADR 0015 D2's shape: a fault that happened before the sentinel started
is still sent.

**It sends at most one message per boot**, and it remembers which boot it has reported in its own
state file beside `sentinel-cursor.json` — not in the ledger, which it may read and may not
write. The sentinel's dedup and rate cap do not apply, for ADR 0021 D6's reason: they key on
journal records and this is not one.

`SCHEDULED_HALT`, `ORDERLY`, `MAINS_OFF_AFTER_SHUTDOWN` and `FIRST_BOOT` are silent. So is
`UNEXPLAINED`, deliberately: it is the bucket, it will catch a pruned predecessor and an
unreadable file, and a bucket that pings is how a ledger teaches its owner to ignore it.

### D8 — The ledger is one JSON file beside the boots it describes, keeps 64 rows, and outlives them

`boot-ledger.json` in `layout(profile).journal` — from the profile, never a literal path
(rule 5). A pydantic model with `extra="forbid"`, read at the boundary, errors through
`validation.complaints`, written staged, fsynced and renamed at `0640`, which is the shape
`sleep-schedule.json`, `notification-rules.json` and `sentinel-cursor.json` all have. The module
is `home_platform.boots`, beside the agents and the services and inside neither; it imports
`home_platform.journal.archive` and is imported by the UI and by both writers.

**Not under `layout(profile).state(unit)`**, which is where the issue expected it: each
unit's state directory belongs to that unit's user at `0750`, and both writers are root
with no capabilities, so they may enter none of them. Putting the ledger in one means
widening who may write that unit's directory or handing a root oneshot `CAP_DAC_OVERRIDE`
— a grant `docs/SECURITY.md` points the other way on, for a file that belongs next to the
archive anyway.

**`KEPT_BOOTS = 64`**, a constant in the module and not a `config.toml` key, on ADR 0011 D5's
ground. A row is a couple of hundred bytes, the archive keeps 14 boots, and the host produced 14
boots in 15 days — so 64 rows is about two months of answers to *"when did this card last lose
power"* and under 16 KB. A row whose boot directory has been pruned keeps its reason and loses
its link; the page says the logs are gone, which is true and is not a default.

### D9 — On a development profile there is no ledger, and the page says that

The boot id, the archive and `journalctl` are all `Capability.SYSTEMD` or the Pi itself, so on a
development profile the writers' entry points `require` and raise rather than inventing a boot
(rule 8, and how the sentinel behaves under ADR 0015 D1). `/boots` then reads *"no boot
history — the journal archive is not available on the development profile"*, in the place the
rows would be. On the Pi, an absent or empty ledger reads *"no boot has been recorded yet"*.
Tests write their own ledger into a temporary directory, which is the store under test and not a
profile default.

### D10 — A boot directory with no shutdown behind it is the boot's last snapshot, and dates its life, never its end

A `<boot-id>/` directory is **the shutdown archive** when its tail carries one of the two
route ids of *Context* 1. Otherwise it is **the boot's last snapshot** (ADR 0011 D8). Every
shutdown archive measured carries a route id, 14 of 14, and a snapshot never does, since
logind writes its line only on the way down.

- **A snapshot is no evidence of a shutdown.** It leaves the reason to the shutdown
  record, the RTC and the anchor, as if no directory were there.
- **Its last record gives the start exactly**, as realtime minus monotonic (D2), and **a
  lower bound on the end** (D5), recorded as `Source.SNAPSHOT`.
- **`Evidence.archive` stays the shutdown archive's alone.** A row resolved from a
  snapshot says its logs end at the snapshot, which `/boots` shows as such.

The test needs no marker file from the snapshot, which keeps ADR 0011 D8's copy the same
copy as the shutdown archive's. It also fails safe. A shutdown record whose copy then failed
leaves the last snapshot in the directory: the boot reads as orderly by the record, and
its end comes from the record's time, never from the snapshot.

## Follow-ups

1 to 3 are filed under #709, which closes when the last of them closes. #450's six
follow-ups are done. Issue 722, ADR 0011 D8's snapshot, waits for the first. #839 builds
`/boots` and #838 takes the Boots section off `/logs`, both in ADR 41's rework (D6).

1. **Feat** — the resolver reads a boot directory with no shutdown behind it as the last
   snapshot: `Source.SNAPSHOT`, the end as the later bound, uptime as a lower bound (D5,
   D10).
2. **Feat** — the two boot rules, `boot_power_loss` off by default, and the sentinel's
   alert waiting for the clock to say how long the Pi was off (D2, D7).
3. **Feat** — the boot history shows the running boot's start, and an uptime and an end
   bounded after a cut as bounds (D2, D5). The one-word *"at most"* fix is issue 714.

## Consequences

**The question #450 asks gets a real answer, and the one real incident is one of them.** The
2026-10-09 wedge would read `POWER_LOSS`, last alive 10:31:28 — which is the class ADR 0011 D4
says the archive misses, answered without making the journal persistent.

**The ledger is right about this host and would be wrong about a different one.**
`POWER_LOSS` rests on an RTC with no backup cell. `docs/MANUAL_STEPS.md` recommends
fitting one, and the day somebody does, nine of these fourteen boots become `UNEXPLAINED`.
That is the trade in the open: the cell buys a board that can still wake itself after a
cut, and it costs the ledger its sharpest signal. `docs/manual-steps/raspberry-pi-host.md`
says so where the recommendation is.

**A real power cut goes unannounced by default.** The operator switches the Pi off at the
wall, and the ledger cannot tell that from an outage, so `boot_power_loss` starts off.
`/boots` still names every `POWER_LOSS`, and one switch turns the alert on.

**A crash or reset with no anchor is dated by its last snapshot**, up to four hours early,
when `metrics.db` has nothing later. The row says which bound it used.

**A boot cut at the wall within four hours of starting keeps no start**, so neither its
uptime nor the gap before the next boot is known. Its row says so.

**Three reasons stay one reason.** A panic, a watchdog reset and a thermal trip are
`CRASH_OR_RESET` until something records a dying kernel, and nothing on this host does.

**Two unit files change and nothing else on the Pi does.** No new unit, no allowlist line, no
manual step — the whole deploy is a `git pull` and `install.sh`, unlike every platform feature
since ADR 0008.

**A card write per boot and per shutdown is added**, each a rewrite of a file under 16 KB. The
journal archive writes about 12 MiB on a long day in the same `ExecStop=` (ADR 0011,
*Consequences*), so the ledger is noise against the thing it indexes.

**The archive has an index and a reader on two pages.** `/boots` lists the boots and
`/logs` reads their records, so the log table has its page to itself (D6). A boot's logs
are one click from its row, and the platform UI has one more page in its sidebar.

**A reason, once recorded, is never recomputed** — so a bug in the resolver is baked into every
row written before the fix, and the fix does not repair history. A row records the evidence it
resolved from, so a later reader can at least see what it was told.

## Alternatives considered

**`Storage=persistent`, so the dying boot records itself.** The only thing that would separate a
panic from a watchdog reset, and it needs no ledger at all for the orderly cases. Rejected on
ADR 0011 D1's ground — the owner declined continuous card writes — and because it answers "what
happened" rather than "how did this boot end": a boot that loses power still writes nothing.
**Reopens** if the rootfs ever moves off the SD card, which is ADR 0011's own condition.

**`ramoops`/`pstore`, so a panic survives into the next boot.** Rejected: `/sys/fs/pstore` is
unconfigured and root-only here (*Context* 7), it needs a `config.txt` and kernel command-line
change that is a manual step outside `production` (ADR 0004 D2), and it buys only the split
inside `CRASH_OR_RESET`. **Reopens** on a second `CRASH_OR_RESET` that nothing else explains.

**Derive everything at read time and keep no file.** Cheap — 143 ms for all 14 boots — and it
was the shape the issue offered. Rejected in D2: the archive is pruned at 14 boots and the clock
evidence dies with its own boot, so a reader a fortnight later derives `UNEXPLAINED` for a boot
that was perfectly explicable at the time. **Reopens** never on cost grounds; cost is measured
and is not the reason.

**Record only at shutdown.** Rejected in D2: the boot that matters most writes nothing on the
way down, and the RTC and anchor evidence does not exist until the *next* boot has started.

**A new `pi-boot-ledger.service`**, which is what ADR 0021 D10 did for the sampler. Rejected in
D3: a sudoers line, an `install.sh` branch, a `docs/MANUAL_STEPS.md` entry and a registry row to
write two short files, when two root units already run at exactly the two moments. **Reopens**
if the boot-side write ever needs an ordering `journal-archive.service`'s `After=` cannot give
it, or if it grows past "append a line".

**The ledger under `layout(profile).state(unit)`, with that directory widened to
group-writable or the writer given `CAP_DAC_OVERRIDE`.** Rejected in D8 on the
permissions. **Reopens** if a unit that already owns a state directory takes over the boot
record — ADR 0021's `platform-metrics` is the candidate, since it is long-running and
already samples the boot id.

**A row in `metrics.db`, or a table in `state.db`.** Rejected: `state.db` is the agent's and this
is the platform's (rule 7), and `metrics.db` belongs to a unit that does not exist yet, runs as
`briefing`, and would make a boot's explanation depend on a sampler being up. **Reopens** under
the same condition as the paragraph above.

**SQLite for the ledger.** ADR 0021 D1's choice, for 1,440 rows a day. Rejected here at one to
three rows a day, where a single atomically-replaced JSON file is the pattern three other state
files in this repository already use. **Reopens** if a row ever grows a series of its own.

**A retained MQTT message — "sleeping until 06:30".** Rejected by ADR 0008 D7 before this issue
existed: the broker dies with the host, so the message cannot outlive the thing it explains.

**Reading the boot time from `journalctl --list-boots`.** The obvious source, one call for every
boot. Rejected in D5 with the measurements: 33 h 32 min out on the live boot, 218.94 h out on
`dae867b5`. **Reopens** if the RTC ever holds time across a mains cut, which is the backup cell
again.

**Alerting on every boot** — "the Pi is back". Rejected: at about a boot a day, and nine of
fourteen of them the operator's own power key, it is a notification that teaches its reader to
mute it. **Reopens** if the board ever runs unattended somewhere nobody can see it.

**Alerting on `UNEXPLAINED`.** Rejected in D7: it is the bucket, and it fires on a pruned
predecessor and an unreadable file as readily as on a fault.

**A `Boots` section on `/logs`, with no page of its own.** The boot history and the log
rows on one address, which is how the section was built. Rejected in D6 under #841: its
fifteen rows sat above the table on every load and pushed it down the page, and the
operator asked for a page of its own. **Reopens** if the boots are only ever read on the
way to their logs, so that the link is a detour every time.

**Inferring the reason from the sleep schedule or from the length of the gap.** Rejected in D4,
on ADR 0021 D5's ground and with `324f91ee` and `809bb14f` as the counterexamples.

**The sentinel writes the start into the ledger once the clock is synchronised.** Rejected
in D2: the ledger is root's, and the sentinel may only read it (D8). It needs the start
only for its own alert, which it computes in memory. **Reopens** under D8's reopening
condition.

**A second root write after `time-sync.target`.** Rejected in D2: it needs a new unit or a
wait that a boot with no network never ends, to record what the shutdown record, the
archive and the snapshot already carry. **Reopens** if a reader needs a dead boot's start
that none of those three holds, often enough to matter.

**The boot write waits for the clock.** Rejected in D2: the previous boot's resolution and
the sentinel's alert would wait with it, on a boot with no network for ever.

**One switch for both reasons, turned off by the operator.** Rejected in D7 by the
operator, 2026-12-16: it would silence `CRASH_OR_RESET` with the wall cuts. **Reopens**
never by itself; two switches cost one enum value.

**`CRASH_OR_RESET` alone alerts, with no switch for `POWER_LOSS`.** Rejected in D7: a real
outage would then have no way to reach the operator. **Reopens** if nobody ever turns the
switch on, and the walk of the notifications finds it dead.

**The snapshot leaves a marker file that the shutdown archive's copy lacks.** Explicit,
and it does not rest on logind's line. Rejected in D10: the route id already tells them
apart, 14 of 14, and a marker would make the two copies of ADR 0011 differ. **Reopens** on
a shutdown archive found without a route id and without a shutdown record, which would
read as a cut.

**Dropping `Shutdown.archived`, which has no reader** (#578, F4). Rejected: D10's change
to the row is additive, a new `Source`, so it needs no migration of a file read with
`extra="forbid"`, and dropping the field would. **Reopens** when the row next changes
incompatibly.

## Sources

- Readings on this Pi, 2026-10-26 from 09:34 CET, after a 7/7 preflight against `rp5` with
  `/srv/home_monitoring` clean at `080a958`: `journalctl --list-boots -o json` over the
  live journal and over all 18 archived journal files; the last 400 records of each of the
  14 archived boot directories, for `__REALTIME_TIMESTAMP`, `__MONOTONIC_TIMESTAMP`,
  `MESSAGE_ID` and the `rpi-rtc` and *"System time advanced to timestamp"* lines; `date`
  and `/proc/uptime` at 09:37:07 and 14:10:24; `ls -l --time-style=full-iso
  /var/lib/home-platform-journal`; `stat` on `/sys/class/watchdog/watchdog0/bootstatus`
  and `/proc/driver/rtc`; `systemctl show -p RuntimeWatchdogUSec -p RebootWatchdogUSec -p
  KExecWatchdogUSec`; `sudo -n -u briefing test -w` and `-r` on the two directories;
  `journalctl -u pi-sleep.service -n 4`.
- #248: the wedge, the recovery at 10:40:08, and
  the note that the archive misses exactly that class.
- ADR 0011, D5: the 8 MiB per-boot archive quantum and the 14-boot reading.
- ADR 0008 *Context*: the RTC keeping time across a halt and losing it across a mains-off
  window, measured on 2026-10-07 — the two observations this ADR extends to fourteen.
- Readings on this Pi, 2026-12-15, after a 7/7 preflight, `production` at `82c72ca`: the
  boot write's `ExecMainStartTimestampMonotonic` and `ExecMainExitTimestampMonotonic`,
  NTP's synchronisation in the journal, `boot-ledger.json`'s 14 rows, and the eight
  sentinel warnings of 2026-11-01 to 2026-11-17. → #578, Stages 1 to 3:
  https://github.com/MichaelWeinhold/home_monitoring/issues/578#issuecomment-7735603991
- The operator, 2026-12-15, on the eight warnings: they cut the power at the wall each
  time. The operator, 2026-12-16, choosing two switches with the power loss off. → #709.
- #582, part 8's walk of the UI, Stage 2 and the operator's requests of 2026-12-23,
  read at `origin/main` `668e2b8`:
  https://github.com/MichaelWeinhold/home_monitoring/issues/582#issuecomment-7988468373
