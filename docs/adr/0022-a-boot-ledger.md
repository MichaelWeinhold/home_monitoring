# 22. Every boot gets a reason, resolved at the next boot and recorded where the journal cannot reach

- **Status:** Accepted
- **Date:** 2026-10-26
- **Issue:** #450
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
`layout(profile).journal / <boot-id>/` at every orderly shutdown (ADR 0011 D2, D3).
`home_platform.journal.archive.boots` enumerates those directories, `sources()` turns them into
the `--file=` arguments the log view already pages through, and `Retention` keeps 14 boots and
256 MB. The Logs page prints *"With N earlier boots archived at shutdown"*. `pi-sleep` logs
`{"event": "halting until the window ends", "wakes": …}` immediately before it calls `halt`.
Nothing reads any of that as a history of boots.

### The issue's premise is half right, and the half that is wrong changes the design

#450 says the board "is halted every night, so *the Pi restarted* is the ordinary case". On this
host that is the intent of ADR 0008 and not what the archive shows. Of the 14 archived boots —
2026-10-09 to 2026-10-24, the whole archive — **exactly one** ended in a scheduled halt, and
that one was #209's end-to-end test. Nine ended with the power key, four with a `reboot`. The
enactor reports `outside every sleep window` every minute, which an absent schedule and a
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
| `layout(profile).state` = `/var/lib/briefing-agent` | `briefing:briefing 0750` | `journal-archive.service` and `pi-sleep.service` are **root with `CapabilityBoundingSet=` empty** and `Group=briefing`, so they may enter and read it and **may not create a file in it** |
| `layout(profile).journal` = `/var/lib/home-platform-journal` | `root:systemd-journal 2750` | both root units write it as its owner; the setgid bit groups new files `systemd-journal`; `platform-ui.service` and `platform-sentinel.service` read it through `SupplementaryGroups=systemd-journal`, which `briefing` itself does not hold |

`sudo -n -u briefing test -w /var/lib/briefing-agent` answers yes and
`-r /var/lib/home-platform-journal` answers no, as ADR 0011 D6 intends.

### The one real incident, as the ledger would have read it

2026-10-09: the board lost all networking at about 10:21 and was recovered at 10:40:08. There is
no archive for the boot that wedged — `docs/pi-history/2026-10-09-pi-went-silent.md` says so,
and marks it as the incident the archive misses. The boot that followed, `0a80544c`, reads
`setting system clock to 1970-01-01T00:00:13` and an anchor of **10:31:28**. So: no archive, the
mains went, and the wedged boot was still alive at 10:31:28 — ten minutes *after* it stopped
answering the network, which is more than the incident record itself could establish.

## Decision

D1 answers question 1, D2 and D3 answer 2, D4 answers 3, D5 answers 4, D6 answers 5, D7
answers 6, D8 answers 7 and D9 answers 8.

### D1 — Eight reasons, each with the evidence that establishes it and the false positive it risks

`Reason` in `home_platform.boots`, resolved for a boot by the boot that follows it:

| Reason | Established by | False positive it risks |
|---|---|---|
| `SCHEDULED_HALT` | the enactor's own ledger record naming the wake time | the intent is recorded and the halt then does not happen. D3 withdraws it: a record whose boot id is still the running one is stale, and the next boot deletes it |
| `ORDERLY` | a shutdown record from `journal-archive`'s `ExecStop=`, or failing that an archive whose tail carries one of the two route ids in *Context* 1. The route — halt, reboot, poweroff, power key — is kept beside it | an operator `systemctl halt` inside a sleep window reads as `ORDERLY` rather than `SCHEDULED_HALT` when the enactor wrote nothing. That is the correct answer: the enactor did not do it |
| `MAINS_OFF_AFTER_SHUTDOWN` | an orderly ending **and** the epoch RTC line at the next boot | none worth naming, and it is the common case: 8 of the 14 boots above. It is a reason of its own precisely so it never alerts |
| `POWER_LOSS` | **no** orderly ending and the epoch RTC line at the next boot | fitting the RTC backup cell removes the signal and this reason degrades to `UNEXPLAINED` — D8. Also: an orderly shutdown whose record *and* archive both failed, followed by the mains going, reads as `POWER_LOSS`. D3 makes that two independent failures rather than one |
| `CRASH_OR_RESET` | no orderly ending, and the RTC kept correct time, so the board reset with the 3V3 rail live | a kernel panic, the watchdog's 1-minute reset, a thermal trip at 110 °C and a wedge the operator reset with power held are **not told apart**. *Context* 7 is why, and D8 names what would separate them |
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
and record that too.** Three writes, and no reader ever derives anything:

1. **At shutdown**, `journal-archive`'s `ExecStop=` appends a shutdown record *before* it
   flushes and copies — orderly, at this time — and marks it archived afterwards. A failed
   archive then reads as "orderly, logs lost" instead of as a power cut, which is the ambiguity
   ADR 0011 D4 hands over.
2. **Before a scheduled halt**, the enactor appends its intent with the wake time.
3. **At boot**, the first write resolves the previous boot's row — reason, route, end, uptime,
   from the evidence of D1 — and opens a row for this boot with its true start and its own clock
   evidence.

A row, once resolved, is never recomputed. Pruning a boot's logs cannot change a reason, and a
reason outlives the logs it describes (D8).

### D3 — The writers are the two root units that already exist, and no new unit ships

`journal-archive.service` gains an `ExecStart=`, which is the boot-side write, and keeps its
`ExecStop=`, which gains the shutdown record. `pi-sleep.service` gains the intent write and
`ReadWritePaths=__JOURNAL_DIR__`. Both already run as root, both already set `Group=briefing`,
and the first already has `ReadWritePaths=__JOURNAL_DIR__`.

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

### D5 — Uptime is exact, the gap is exact when the predecessor was archived and bounded when it was not

- **Uptime** is the monotonic timestamp of the boot's last record — `up` in the *Context* table.
- **Start** is realtime minus monotonic, from a record written after the clock was corrected.
  **Never `first_entry`**, which was out by 33 h 32 min on the live boot and by 218.94 h on
  `dae867b5`.
- **The gap** is this boot's start minus the previous boot's end. Archived, the end is the
  journal's last record and the gap is exact — *"off for 33 h 27 min"*.
- Unarchived, the end is **bounded, and the bound is stated as one**: the anchor the next boot
  logs, which ran 0 to 5.2 minutes behind the real end across nine observations. The row reads
  *"off for at least 9 h 12 min — last alive 22:59:41, give or take a few minutes"*, and it says
  that rather than a single number, because a single number there would be a guess with four
  decimal places.

The ledger does not read `metrics.db`, and the series is **not** the better bound where the
anchor exists: ADR 0021 D4, as amended on 2026-10-26, commits every fifteen samples and so loses
up to fifteen minutes at a power cut, against the anchor's measured 0 to 5.2. Where the series
earns its place is the case with no anchor at all — a board that reset with the mains on, where
the RTC held and systemd therefore logged nothing. So the page takes the **later** of the two
bounds and names which one it used, as a follow-up; the ledger depends on neither.

### D6 — A `Boots` section on `/logs`, and `PAGES` does not change

`/logs` already is the address of the archive: it reads every archived boot through `--file=`,
and it already counts them in a sentence. One row per boot above the filters — reason, when it
started, how long it was up, the gap before it, and a link that filters the log view to that
boot's own span. The link needs no new `Filter` field, because a row carries an exact start and
end and `since`/`until` already exist.

A second page for the same subject would split it across two addresses, which is ADR 0021 D8's
ground for keeping the sparklines on `/monitor`. `/monitor` takes the reason for a series gap
from the ledger when #461 renders those gaps, which is what ADR 0021 D5 promises.

### D7 — `POWER_LOSS` and `CRASH_OR_RESET` alert, once, under their own rule; nothing else does

`Rule.BOOT_UNEXPECTED` in `home_platform.notify.rules`, labelled *"The Pi came back from a boot
that did not end in a shutdown"*, so `/config/notifications` shows a switch for it (ADR 0015 D3)
and `Rules.allowed` defaults it on. A `Notification` at `warning` on `home/notify/sentinel/telegram`,
the path ADR 0013 D1 and ADR 0021 D6 already use. `bus/contracts.py` gains nothing.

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
`validation.complaints`, written staged-then-renamed at `0640`, which is the shape
`sleep-schedule.json`, `notification-rules.json` and `sentinel-cursor.json` all have. The module
is `home_platform.boots`, beside the agents and the services and inside neither; it imports
`home_platform.journal.archive` and is imported by the UI and by both writers.

**Not under `layout(profile).state`**, which is where the issue expected it: that directory is
`briefing:briefing 0750` and both writers are root with no capabilities, so putting it there
means widening who may write the agent's state directory or handing a root oneshot
`CAP_DAC_OVERRIDE` — a grant `docs/SECURITY.md` points the other way on, for a file that belongs
next to the archive anyway.

**`KEPT_BOOTS = 64`**, a constant in the module and not a `config.toml` key, on ADR 0011 D5's
ground. A row is a couple of hundred bytes, the archive keeps 14 boots, and the host produced 14
boots in 15 days — so 64 rows is about two months of answers to *"when did this card last lose
power"* and under 16 KB. A row whose boot directory has been pruned keeps its reason and loses
its link; the page says the logs are gone, which is true and is not a default.

### D9 — On a development profile there is no ledger, and the page says that

The boot id, the archive and `journalctl` are all `Capability.SYSTEMD` or the Pi itself, so on a
development profile the writers' entry points `require` and raise rather than inventing a boot
(rule 8, and how the sentinel behaves under ADR 0015 D1). The Boots section then reads *"no boot
history — the journal archive is not available on the development profile"*, in the place the
rows would be. On the Pi, an absent or empty ledger reads *"no boot has been recorded yet"*.
Tests write their own ledger into a temporary directory, which is the store under test and not a
profile default.

## Follow-ups

Filed under #450, which closes when the last of them closes. The first is the dependency; 2, 3
and 4 wait for it, and 5 waits for ADR 0021's #459 and #461 as well.

1. **Feat** — `home_platform.boots`: the model, the resolver with D1's eight reasons, the three
   write paths, retention and the development behaviour (D1, D2, D4, D5, D8, D9).
2. **Feat** — the two unit changes and their install tests: `journal-archive.service`'s
   `ExecStart=`, `pi-sleep.service`'s intent write and its `ReadWritePaths=` (D3).
3. **Feat** — the `Boots` section on `/logs`, with the per-boot log link (D6).
4. **Feat** — `Rule.BOOT_UNEXPECTED`, the sentinel's one alert per boot and its own
   last-reported-boot state (D7).
5. **Feat** — bound an unarchived boot's end by the later of the anchor and `metrics.db`'s last
   committed sample, on the Boots section (D5), blocked by #459 and #461.
6. **Chore** — `docs/ARCHITECTURE.md` gains the ledger beside the archive, and
   `docs/MANUAL_STEPS.md`'s RTC backup-cell recommendation gains the sentence that fitting the
   cell removes the signal `POWER_LOSS` rests on.

## Consequences

**The question #450 asks gets a real answer, and the one real incident is one of them.** The
2026-10-09 wedge would read `POWER_LOSS`, last alive 10:31:28 — which is the class ADR 0011 D4
says the archive misses, answered without making the journal persistent.

**The ledger is right about this host and would be wrong about a different one.** `POWER_LOSS`
rests on an RTC with no backup cell. `docs/MANUAL_STEPS.md` recommends fitting one, and the day
somebody does, nine of these fourteen boots become `UNEXPLAINED`. That is the trade in the open:
the cell buys a board that can still wake itself after a cut, and it costs the ledger its
sharpest signal. Follow-up 6 writes it down where the recommendation is.

**Three reasons stay one reason.** A panic, a watchdog reset and a thermal trip are
`CRASH_OR_RESET` until something records a dying kernel, and nothing on this host does.

**Two unit files change and nothing else on the Pi does.** No new unit, no allowlist line, no
manual step — the whole deploy is a `git pull` and `install.sh`, unlike every platform feature
since ADR 0008.

**A card write per boot and per shutdown is added**, each a rewrite of a file under 16 KB. The
journal archive writes 8–16 MiB in the same `ExecStop=` (ADR 0011, amendment), so the ledger is
noise against the thing it indexes.

**The Logs page grows a second subject.** It is the archive's index and the archive's reader on
one address, which is deliberate (D6) and is the first time that page has shown anything that is
not a log line.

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

**The ledger under `layout(profile).state`, with the directory widened to group-writable or the
writer given `CAP_DAC_OVERRIDE`.** Rejected in D8 on the measured permissions. **Reopens** if a
writer that already runs as `briefing` takes over the boot record — ADR 0021's
`platform-metrics` is the candidate, since it is `briefing`, long-running and already samples the
boot id.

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

**Inferring the reason from the sleep schedule or from the length of the gap.** Rejected in D4,
on ADR 0021 D5's ground and with `324f91ee` and `809bb14f` as the counterexamples.

## Sources

- Readings on this Pi, 2026-10-26 from 09:34 CET, after a 7/7 preflight against `rp5` with
  `/srv/home_monitoring` clean at `080a958`: `journalctl --list-boots -o json` over the live
  journal and over all 18 archived journal files; the last 400 records of each of the 14 archived
  boot directories, for `__REALTIME_TIMESTAMP`, `__MONOTONIC_TIMESTAMP`, `MESSAGE_ID` and the
  `rpi-rtc` and *"System time advanced to timestamp"* lines; `date` and `/proc/uptime` at
  09:37:07 and 14:10:24; `ls -l --time-style=full-iso /var/lib/home-platform-journal`;
  `stat` on `/sys/class/watchdog/watchdog0/bootstatus` and `/proc/driver/rtc`;
  `systemctl show -p RuntimeWatchdogUSec -p RebootWatchdogUSec -p KExecWatchdogUSec`;
  `sudo -n -u briefing test -w` and `-r` on the two directories;
  `journalctl -u pi-sleep.service -n 4`.
- `docs/pi-history/2026-10-09-pi-went-silent.md`: the wedge, the recovery at 10:40:08, and the
  note that the archive misses exactly that class.
- `docs/pi-history/journald.md`: the 8 MiB per-boot archive quantum and the 14-boot reading of
  2026-10-24.
- ADR 0008 *Context*: the RTC keeping time across a halt and losing it across a mains-off
  window, measured on 2026-10-07 — the two observations this ADR extends to fourteen.
