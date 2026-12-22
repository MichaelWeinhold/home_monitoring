# 21. The host's health is sampled once a minute into its own SQLite file, by its own unit, and only a storage forecast alerts

- **Status:** Accepted
- **Date:** 2026-12-22
- **Issue:** #446; the rewrite under #772
- **Supersedes:** nothing. It corrects the write-volume sentence in `docs/ARCHITECTURE.md`,
  *Storage*, which this decision makes an order of magnitude too small, and the same section's
  claim that `/var/log` is Log2Ram-backed, which the host contradicts.

## Context

#446 asks for "a metrics history, so `/monitor` has a past tense". Today `home_platform.host`
reads the SoC temperature, `/proc/meminfo`, `/proc/loadavg`, `/proc/uptime`, the filesystem
holding the state directory and two hwmon sensors **on demand**, `home_platform.ui.monitor`
turns them into gauges, and `/monitor/stream` re-renders those every five seconds. Nothing is
kept. "Was it hot when the unit died", "is the card filling up" and "did load spike before last
night's halt" have no answer, and every threshold in `ui/monitor.py` — `HOT`, `CRITICAL`,
`FULL`, `EXHAUSTED`, `BUSY`, `OVERLOADED` — is instantaneous.

### What the host has, read on 2026-10-26 at 09:04 CET

The preflight was 7/7 beforehand, and every reading below is a read that changes nothing.

| Reading | Value |
|---|---|
| Root filesystem | `/dev/mmcblk0p2`, ext4, `rw,noatime`, 58 GB, 13 GB used — **the SD card**, and the state directory is on it |
| Card | `USD00`, type `SD`; 512-byte sectors |
| Log2Ram | **absent** — measured `not-found` on 2026-10-07 (`docs/manual-steps/journald.md`), and `docs/ARCHITECTURE.md` still says `/var/log` is backed by it |
| hwmon | `cpu_thermal`, `rp1_adc`, `pwmfan`, `rpi_volt` — `rpi_volt` exposes only `in0_lcrit_alarm`, a present-tense flag |
| Thermal trips | `thermal_zone0`: four `active` trips at 50, 60, 67.5 and 75 °C, all driving `pwm-fan`, and one `critical` at 110 °C. **There is no `passive` trip**, so the kernel never caps the CPU frequency itself |
| cpufreq | `cpufreq-dt`, 1.5–2.4 GHz, `scaling_cur_freq` world-readable |
| Throttle state | `vcgencmd get_throttled` answers `throttled=0x0` to the operator, but `/dev/vcio` is `root:root 0600` and `briefing` is in no supplementary group, so **no platform unit can read it**. The Pi 5 has no `get_throttled` node in sysfs |
| Card writes, quiet | 6,376 sectors in 09:33:06–09:48:06 — 3.3 MB a quarter hour, **about 310 MB a day** |
| Card writes, `apt upgrade` | 2,006,104 sectors — 1.03 GB — in 09:04:46–09:19:46, nearly all of it the hand-run `apt update` and `apt upgrade` of 09:13–09:16 |

So the one reading that answers "was it throttling" directly is the one no unprivileged process
can make. What can be read is the temperature. Raspberry Pi documents 85 °C as the limit on
every model, with the Arm cores throttled progressively from 80 °C on the Pi 4, and gives no
separate Pi 5 figure [R1]; `CRITICAL` already sits at 80 °C. With no `passive` trip, nothing
but the firmware caps the clock. The same page's fan schedule, 50 to 75 °C, is the four
`active` trips above.

### What a series costs on this card, measured

Measured with SQLite 3.54.1 on the laptop, in WAL mode with `synchronous=NORMAL`, appending one
day of rows to a table already holding 90 days. The benchmark row is the timestamp, the boot id
and five readings, and it costs **80 bytes** on disk; D2's row carries two more integers, so
call it under 100.

| Commit every | Commits a day | WAL a day | Checkpoint a day | WAL frames per commit |
|---|---|---|---|---|
| 1 sample | 1,440 | 6.17 MB | 6.14 MB | 1.04 |
| 5 samples | 288 | 1.52 MB | 1.51 MB | 1.28 |
| 15 samples | 96 | 0.75 MB | 0.75 MB | 1.91 |
| 60 samples | 24 | 0.42 MB | 0.41 MB | 4.21 |

A commit costs one 4 KiB page frame almost regardless of how much it carries, and a checkpoint
writes at most that much again into the database file. So one commit a minute is **at most
about 12 MB a day** at the filesystem, a five-minute batch about 3 MB, and the file itself grows
by 115–140 KB a day. For
scale: the journal archive writes 8–16 MiB to the same card at every orderly shutdown (ADR 0011,
amendment), and the host already writes about 310 MB a day when nothing is happening. D4's
1.5 MB a day is half a percent of that; a monthly `apt upgrade` writes about a gigabyte in three
minutes.

The endurance arithmetic is not close. 12 MB a day is 4.4 GB a year. A 64 GB card rated for even
a few hundred program/erase cycles absorbs tens of terabytes, so a tenfold write amplification
inside the card still leaves the series two orders of magnitude inside its life. **That last
sentence is an estimate**: the card's rating is not published for `USD00`, and its internal
amplification is not measurable from the host. It counts bytes, and the card wears by the write;
D4 is decided on that count instead.

`docs/ARCHITECTURE.md`, *Storage*, calls "a few hundred small rows a day" negligible. 1,440
rows a day is a different order of rows and the same order of negligible.

### What reading it costs

On the same 90-day table, 131,040 rows, bucketed by `GROUP BY` on the primary key range: 24
hours into 288 buckets in **0.67 ms**, seven days into 168 in **2.7 ms**, 90 days into 90 in
**44 ms**. The Pi 5 is slower than the laptop by a factor this ADR does not measure, so the
90-day figure is the one to keep away from a five-second loop.

### What the sleep schedule does to a series

ADR 0008 halts the board on a schedule, and the boot after a power-off read the **previous
evening's** clock for 46 seconds before NTP corrected it, the one time it was measured
(2026-10-07; `docs/manual-steps/raspberry-pi-host.md`). A sample written in that window is stamped hours in the past. ADR 0008 D8 already
gates the enactor on `NTPSynchronized` for the same reason.

## Decision

The issue asks ten questions. D1 answers 1, D2 answers 2, D3 answers 3, D4 answers 4, D5 answers
5, D6 answers 6, D7 answers 7, D8 answers 8, D9 answers 9 and D10 answers 10.

### D1 — The series is `metrics.db`, a SQLite file of its own under `layout(profile).state`

In `platform-metrics`'s own state directory, `layout(profile).state("platform-metrics")`,
never a literal path (architecture rule 5). It is the platform's, so it is not a table in
`state.db`, which is the agent's (rule 7). WAL, `synchronous=NORMAL`, `STRICT` tables, as
`docs/ARCHITECTURE.md`, *Storage*, already prescribes for SQLite here.

The code is `home_platform.metrics`, beside the agents and the services and inside neither: the
store, the sampler and the forecast, with the UI and the sampling unit both importing it.

**It is not journal lines**, and journald stays out of the answer for three reasons that each
suffice. The journal is volatile (ADR 0011 D1), so a series in it is gone at every boot that is
not archived — and the boot that ended in a crash is exactly the one with no archive (ADR 0011
D4). The archive keeps 14 boots (ADR 0011 D5), so a series in it is two weeks long and pruned by
boot count rather than by age. And a 90-day sparkline from journal lines is a parse of every
JSON record in fourteen boots' files on every page load. ADR 0001 D9 chose journald for logs,
which are read as text by the unit that wrote them; a series is read as numbers across days.

### D2 — Five readings, once a minute, and neither uptime nor under-voltage is one of them

One row per sample: `at` in UTC epoch seconds, the boot id from
`/proc/sys/kernel/random/boot_id`, and **temperature**, **memory available** and **total**,
**storage free** and **total**, **one-minute load**, and **fan speed** — the readings
`home_platform.host` already makes, read through it and not again. A reading that raises
`CapabilityError` is stored as `NULL` for that column, and the row is still written: a missing
sensor is a fact about that minute, not a reason to lose the others.

**Sixty seconds**, because the load average is itself a one-minute mean, so sampling it faster
records the same number twice; and because the temperature moves over tens of seconds, not
seconds. The live gauges keep their five-second refresh: that is the present tense, and this is
the past.

**Uptime is not a series** — it is a straight line between boots, and the boot id carries what it
would have said. **Under-voltage is an event.** `in0_lcrit_alarm` is a present-tense flag, so a
minute's sample misses every sag shorter than the minute, and the kernel already writes the event
into the journal, where `platform-sentinel` and the log view see it. **The fan is sampled**: its
speed is continuous, and it is the cooling the temperature series has to be read against.

**The throttle bitfield is not sampled**, because no platform unit can read it (*Context*).
"Was it throttling" is answered by the temperature series against `CRITICAL`, and the page says
that it is the temperature and not the firmware's flag.

### D3 — Minute rows are kept for 90 days and never downsampled, as constants

`KEPT = timedelta(days=90)` and a backstop `CEILING` of 64 MB in `home_platform.metrics`,
constants and not `config.toml` keys, on the ground ADR 0011 D5 gave: the agent parses
`config.toml` with `extra="forbid"`, and a platform setting there is rule 7 broken. Rows older
than `KEPT` are deleted at the sampler's start and once a day after; past `CEILING`, the oldest
day goes until the file fits. Freed pages are reused, and there is no `VACUUM`, which would
rewrite the whole file on the card.

90 days at full resolution is 10–12 MB (*Context*), so there is nothing to downsample *for*.
Hourly and daily tables would be a second and third copy of the same truth, with a job to keep
them in step and a boundary where the resolution changes under the reader's cursor. Every
aggregate the page wants is a `GROUP BY` over the primary key at read time.

### D4 — Fifteen samples to a commit, because the card's wear is counted in writes, not bytes

The sampler holds each sample in memory and commits every fifteen samples, one transaction per
quarter hour: 96 commits a day instead of 1,440, and about 1.5 MB a day at the filesystem
instead of about 12 MB (*Context*). The bytes were never the concern. A flash card erases and
rewrites a whole block for a write of any size, so its life is spent per write, and a write
every minute for years is the pattern SD cards die of. A sixteenth of the writes is the larger
saving, and it costs nothing else the platform has.

What it costs is the samples not yet committed:

- **A stop commits what it holds.** `SIGTERM`, the nightly halt (ADR 0008) and a deploy's
  restart all flush the batch before the process exits, so an orderly stop loses nothing.
- **A crash or a power cut loses up to fifteen minutes** — the minutes before it, which
  are the ones "did load spike before the halt" asks about. The operator chose the card
  over those minutes on 2026-10-26, under #446 and before any of this was built: one
  commit a sample was the first answer, and is now a rejected alternative. The live gauges
  on `/monitor` still read the host directly.
- **The series lags the gauges by up to fifteen minutes.** The sparkline ends at the last
  commit, and says when that was.

`synchronous=NORMAL` and the default `wal_autocheckpoint` stay.

### D5 — The gap is drawn as a gap, the boot id says which kind, and the ledger says why

The sampler writes nothing until `NTPSynchronized` is `yes`, read the way ADR 0008 D8's enactor
reads it, and that check moves out of `home_platform.sleep` into a shared module so both use one
copy. So no row carries the previous evening's clock, and the first minute or so of each boot is
simply absent.

**A series line is never drawn across a missing interval.** Two consecutive rows more than two
intervals apart are a gap, and the page breaks the line there. The rows on either side say which
kind of gap it is, and that is all the series says:

- **a different boot id** — the host was down. Whether that was a scheduled halt, an
  orderly reboot or a power cut is a question about the boot, and the boot ledger
  (ADR 0022) answers it. `ui/history.py` labels the gap "the Pi was off", followed by the
  ledger's reason for that boot, and with no reason when the ledger has none worth saying.
- **the same boot id** — the host was up and the sampler was not. The page says "the
  sampler was not running", and its `SystemStatus` and journal say why.

The series does not read `sleep-schedule.json` to label a gap as planned. ADR 0008 D7 computes
the *next* transition from the schedule; a past gap labelled from today's schedule is a guess
about a window the operator may since have changed, and architecture rule 8's spirit is to say
"unknown" rather than return something plausible.

### D6 — Only the storage forecast alerts, once a day at most, under its own rule

A least-squares slope of storage free over the last **7 days** of samples, with at least **3**
distinct days present. When the projection crosses `EXHAUSTED` within **14 days**, the sampler
publishes a `Notification` at `warning` on `home/notify/metrics`, the way `platform-updates`
does under ADR 0013 D1 — "the card is filling: about 9 days left at this rate" — and the forecast
is also shown beside the storage gauge whether it alerts or not.

**Storage is the only reading with a trend worth forecasting.** It is the one that only grows
between interventions. Temperature, memory and load revert to their mean every night; a slope
over them is noise, and their bad cases are already instantaneous and already seen by the kernel,
the journal and the sentinel.

It gets **a rule**: `Rule.STORAGE_FORECAST` in `home_platform.notify.rules`, labelled "The
storage forecast says the card fills within two weeks", so `/config/notifications` shows a switch
for it (ADR 0015 D3). The sampler reads the rules file while it runs, as the sentinel does.

**The sentinel's dedup and cap do not apply.** They live in `home_platform.sentinel.watch` and key
on journal records; this is not one. It carries its own, which is simpler because it is one
alert: sent at most once per 24 hours while the forecast holds, with the last send's time kept in
`metrics.db` so a nightly boot does not resend it.

The constants are placeholders until a month of the card's free space has been read on a
board that runs all day. The samples so far come from a board that is off most days, and a
7-day fit over those says little.

### D7 — The bus gains nothing

The series is local: the broker dies with the host, so a retained series could not outlive the
boot it describes (ADR 0008 D7's argument), and the five reading topics in `bus/contracts.py` are
for sensors in rooms, not the host (ADR 0014 D7 says Pi health is its own source). The sampler
announces `SystemStatus` like every service and publishes D6's alert on
`home/notify/metrics`. `bus/contracts.py` does not change.

### D8 — A sparkline beside each gauge on `/monitor`, and no new page

Each gauge that has a series — temperature, storage, memory, load and fan — gains the last
24 hours as a sparkline, re-rendered with the gauges on `/monitor/stream`; at 0.67 ms a read
that is cheap enough for the five-second loop. Each gauge links to a range view of 7 and 90
days, rendered on request and never streamed, because the 90-day read is the expensive one. The
storage gauge carries D6's forecast in its detail line.

The sparkline is an inline SVG rendered server-side by the Jinja template: ADR 0005 D1's
no-build-step frontend, and a `Content-Security-Policy` of `default-src 'self'` that a charting
library from a CDN would break. `PAGES` does not change, because `/monitor` already is the Pi's
health page; a second page for the same readings in the past tense would split one subject across
two addresses.

`platform-ui.service` runs as its own user and reads `metrics.db` through
`SupplementaryGroups=platform-metrics`, a read grant into the sampler's state directory
(`docs/SECURITY.md`). It opens the file read-only.

### D9 — In development there is no series, and the page says why

Every reading is `Capability.PI_HARDWARE`, so on a development profile the sampler's `run` raises
at start rather than writing a file of `NULL`s (architecture rule 8, and how
`platform-sentinel` behaves under ADR 0015 D1). The page's sparkline slot then reads "no history —
the host's readings are not available on the development profile", in the place the sparkline
would be. On the Pi, an empty or absent `metrics.db` reads "no history recorded yet", which is
true and is not a default.

Tests write their own `metrics.db` into a temporary directory, which is the store under test and
not a profile default.

### D10 — `platform-metrics` is its own long-running unit

A console script with `run` and `check-config`, `platform-metrics.service` with
`Type=notify`, `PartOf=home-monitoring.target`, `After=mosquitto.service`, `READY=1` once
the broker has accepted it, and one line in `home_platform.registry.UNITS` at
`Control.WATCH` with `bus="metrics"` — the shape ADR 0015 D1 gave the sentinel. It runs as
its own user, `platform-metrics`, writes only to `StateDirectory=platform-metrics`, and
needs no supplementary group, because `/proc`, `/sys/class/thermal` and `/sys/class/hwmon`
are world-readable; ADR 0001 D10's confinement otherwise. It opens no port (rule 4).

**Not a job in `platform-ui`**: that ties the series to the page's lifetime, the UI holds
`Control.RESTART` from its own dashboard, and every restart would be a hole in the series —
and an agent and a service importing each other's job is what rule 7 forbids. **Not a timer**:
one Python start a minute is 1,440 interpreter starts a day on a four-core board to do one
second's work each, where a long-running process sleeps between samples. **Not a job in the
sentinel**: the sentinel's failure is "no alert reaches the operator", and sharing a process makes
a hung sampler one of the ways that happens.

A new unit means a new allowlist line in `deploy/sudoers/020_briefing-deploy`, a branch in
`install.sh`, and a `docs/MANUAL_STEPS.md` entry before the promotion that carries it, as the
sentinel did.

## Follow-ups

Filed under #446, which closes when the last of them closes. #460, #461 and #462 wait for #459, and #462 for #460 as well:

1. #459 **Feat** — `home_platform.metrics`: the `metrics.db` schema, the sampler, retention and the
   clock gate moved into a shared module (D1–D5, D9).
2. #460 **Feat** — `platform-metrics.service`: the unit, its registry line, `install.sh`, the sudoers
   lines and the `docs/MANUAL_STEPS.md` entry (D10).
3. #461 **Feat** — sparklines, gaps and the 7- and 90-day range on `/monitor` (D5, D8, D9).
4. #462 **Feat** — the storage forecast, its notification and `Rule.STORAGE_FORECAST` (D6).
5. #463 **Chore** — `docs/ARCHITECTURE.md`, *Storage*: the write volume as measured here, `metrics.db`
   beside the other two files, and no Log2Ram.

## Consequences

- `/monitor` answers "what was it like" for 90 days, at a minute's resolution, with the gaps
  drawn where the host was down rather than papered over.
- The card takes 96 more commits a day, about 1.5 MB, and one more Python process runs on the
  board. Neither is free and both are measured above.
- A crash or a power cut loses up to fifteen minutes of the series, and the sparkline trails the
  live gauges by as much (D4).
- A new platform unit joins the registry, the sudoers allowlist and the install path, and the
  promotion that carries it has a manual step.
- "Was it throttling" stays an inference from the temperature. The direct answer needs a grant
  this ADR refuses below.
- A gap is labelled "the Pi was off", with the ledger's reason for that boot, or "the
  sampler was not running". The series itself carries no reason.
- The forecast's three constants are placeholders until a month of samples exists from a
  board that runs all day.

## Alternatives considered

**More journal lines.** A structlog line per sample, read back from the journal and its archive.
It reuses everything and adds no file. Rejected in D1: volatile, pruned at 14 boots, lost on the
boot that crashed, and parsed in full on every read. **Reopens** if the journal is ever made
persistent, which ADR 0011 D1 declined.

**Prometheus and `node_exporter`, or Netdata.** The standard answer, with a query language and
dashboards for free. Rejected because each is a listening HTTP endpoint, which architecture rule 4
forbids, and a second store with its own retention on the same card. **Reopens** if the platform ever runs on more than
one host and the series has to be collected from several.

**`rrdtool`.** A fixed-size round-robin file is the classical answer to card wear, since it never
grows. Rejected because the file is small anyway (D3), D4 already cuts the writes to 96 a day, and it
is a C library with a format the rest of the platform cannot query, beside a SQLite it already
uses. **Reopens** if a measured write rate from `metrics.db` ever matters to the card.

**One commit per sample.** Keeps every minute up to a crash, at fifteen times D4's writes.
Rejected in D4 on the operator's call of 2026-10-26: a write a minute for years is the
pattern that wears a card out. **Reopens** if a crash is diagnosed and the fifteen minutes
before it are what was missing, or if the state directory moves to storage that is not an
SD card.

**The series in `/run`, copied to the card at shutdown**, the way ADR 0011 archives the journal.
No card writes while running. Rejected because a crash or a power cut loses the whole boot's
series, and that is the boot worth reading. **Reopens** with a measured card-wear problem that
D4's rate still causes.

**Hourly and daily rollup tables.** Rejected in D3: the full resolution fits, and the 90-day read
is 44 ms on the laptop. **Reopens** if that read, timed on the Pi, is slow enough to be felt on a
page load — the measurement this ADR did not make.

**Granting `platform-metrics` access to `/dev/vcio`**, so the throttle bitfield can be
sampled. The direct answer to "was it throttling". Rejected because the VideoCore mailbox
is a firmware interface that can set clocks and voltages, and a process that may ask it
the throttle state may ask it anything; a temperature from sysfs answers almost the same
question with no grant. **Reopens** if a throttle event is ever seen that the temperature
series does not explain.

**A `platform-metrics` that publishes every sample on the bus**, for a later subscriber. Rejected
in D7: no subscriber exists, and the broker dies with the host. **Reopens** when a consumer
outside the host wants the series live.

**Labelling a gap from `sleep-schedule.json`.** Cheap, and right most nights. Rejected in D5: it
reads today's schedule onto yesterday's gap. **Reopens** never on its own; #450 is the answer to
the question it would be guessing at.

**A trend alert on temperature, memory or load.** Rejected in D6: they revert nightly, and their
bad cases are instantaneous ones that are already reported. **Reopens** if a slow drift — a fan
wearing out, a leak across days — is ever seen in the series that no instantaneous threshold
caught.

## Sources

- Readings on this Pi, 2026-10-26 from 09:04 CET, after a 7/7 preflight: `/sys/block/mmcblk0/stat`
  at 09:04:46 and 09:19:46, and `/proc/diskstats` once a minute from 09:33:06 to 09:48:06; `findmnt`, `df -h`, `/sys/class/hwmon/*/name`,
  `/sys/class/thermal/thermal_zone0/trip_point_*`, `/sys/devices/system/cpu/cpu0/cpufreq/*`,
  `ls -l /dev/vcio`, `id briefing`, `vcgencmd get_throttled` as the operator.
- The write and read benchmarks behind the two *Context* tables: SQLite 3.54.1 through Python's
  `sqlite3` on the laptop, WAL with `synchronous=NORMAL` and `wal_autocheckpoint=0` so each day's
  frames could be counted, a `STRICT` table of `at INTEGER PRIMARY KEY` and six columns, 90 days
  pre-filled.
- `docs/manual-steps/raspberry-pi-host.md`: the previous evening's clock after a power-off,
  46 seconds of it on 2026-10-07.
- `docs/manual-steps/journald.md`: no Log2Ram. ADR 0011, D5: the 8 MiB per-boot archive
  quantum.
- [R1] Raspberry Pi documentation, *Frequency management and thermal control*: "a limit which
  we define as 85°C on all models"; on the Pi 4, "between 80°C and 85°C, the Arm cores will be
  progressively throttled back"; no Pi 5 threshold is stated —
  https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#frequency-management-and-thermal-control
