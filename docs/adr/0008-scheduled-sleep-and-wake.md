# 8. Scheduled sleep is a halt plus an RTC alarm, enacted by its own user and set by the UI

- **Status:** Accepted
- **Date:** 2026-12-24
- **Issue:** #18; D10 under #289; D2's rate, D11 and the rewrite under #771; D2, D5 and
  D9 under #791; D2, D9 and D11 as a resident loop under #797; D9 under #870; D4 and D5
  under #820, as ADR 0040 D8 decided
- **Supersedes:** nothing. **Amends ADR 0005 D7**, which named its own reopen condition —
  "the UI gains any privileged action" — and this is the first one.

## Context

#18 asks for a panel that sets "when it shoud be active", on the strength of "my raspery
is able to sleep". Both halves needed checking before anything was designed, because the
issue's only pointer is a repository `AGENTS.md` forbids reading, and because two facts
about this Pi that lived in tracked files turned out to be false the first time anybody
looked (ADR 0004, *Context*).

Everything below was measured on the Pi on 2026-10-06 and re-read on 2026-10-07, after
`scripts/pi_preflight.py` passed checks 1–7 on both days. The probes were read-only:
nothing was written, installed or removed.

### The Pi is already configured to wake itself

| What | Value |
|---|---|
| Model | Raspberry Pi 5 Model B Rev 1.1, firmware `2226a853` (2025-12-08) — re-confirmed 2026-10-07 |
| RTC | `rpi-rtc soc@107c000000:rpi_rtc` as `rtc0` |
| `/sys/class/rtc/rtc0/wakealarm` | empty — no alarm set; `root:root 0644` |
| `POWER_OFF_ON_HALT` | `1` |
| `WAKE_ON_GPIO` | `0` |
| `RTC in local TZ` | `no` — the RTC runs UTC, the host is `Europe/Berlin` |
| RTC backup battery | **absent** — `/sys/class/power_supply/` is empty and no `rtc_bbat_vchg` is set, so charging is off |
| `rtcwake` | not installed |
| Cold boot | `2.341s + 12.042s = 14.384s` on 2026-10-06, `2.962s + 16.017s = 18.980s` on 2026-10-07 |
| `/sys/power/state` | **empty** — the kernel offers no sleep state at all, not even `freeze` |
| Journal storage | `Storage=volatile`, set by the vendor drop-in `/usr/lib/systemd/journald.conf.d/40-rpi-volatile-storage.conf` |
| Boots in the live journal | **one** — a volatile journal starts empty at every boot; ADR 0011 archives the others |

`POWER_OFF_ON_HALT=1` with `WAKE_ON_GPIO=0` is exactly the pair the official RTC
documentation tells you to set, and it is already set, so **this decision requires no
EEPROM change**. The documented mechanism is two lines:

```
echo +600 | sudo tee /sys/class/rtc/rtc0/wakealarm
sudo halt
```

which "halts the board into a very low-power state, then wakes and restarts after 10
minutes", drawing ~3 mA while down. → `raspberrypi/documentation`,
`computers/raspberry-pi/rtc.adoc`.

### The wake is observed, and the RTC does survive a halt

Measured on **2026-10-07 at 21:34:34 CEST**, with the alarm armed by hand, the PSU
connected and switched on throughout, and nobody touching the board. `+120` was written to
the alarm file and read back as the absolute epoch `1791401674`, so the driver resolved
the relative form itself:

| What | Measured |
|---|---|
| Alarm armed, read back | `1791401674` = 21:34:34 CEST, from `+120` |
| Kernel start after the alarm fired | **~12.6 s** — bootloader and firmware, before `/proc/uptime` begins |
| Boot | `1.710s` kernel + `12.435s` userspace = **14.146 s** |
| `ssh` answering | **29 s** after the alarm epoch |
| Clock reporting synchronised | uptime **51 s**, so ~64 s after the alarm |
| RTC across the halt | **kept counting** — `rtc_date: 2026-10-07`, correct on return |
| Alarm afterwards | `alarm_IRQ: no`, `alrm_pending: no`, `wakealarm` empty — fired and cleared |

So **D1 works on this board as documented**, the alarm clears itself, and the whole wake
costs about a minute from fired alarm to a host that can send. The third cold-boot figure
also lands inside the spread already in the table above.

This is **one** observation, on one firmware, with one alarm 120 s out. It is enough to
accept D1 and not enough to call the mechanism characterised; D3 exists because an alarm
that silently fails to take is the one unrecoverable state. A configured window has since
halted the board at 20:40:00 and woken it at 20:47:14 on 2026-10-09 (D10).

The overnight power cycle of 2026-10-06 measures the opposite case — mains off rather than
halted, with no alarm armed. What the records show, read on 2026-10-07:

```
kernel: rpi-rtc soc@107c000000:rpi_rtc: setting system clock to 1970-01-01T00:00:14 UTC (14)
systemd[1]: System time advanced to timestamp on /var/lib/systemd/timesync/clock: Tue 2026-10-06 23:22:33 CEST
systemd-timesyncd[381]: Timed out waiting for reply from … (2.debian.pool.ntp.org).
systemd-timesyncd[381]: Initial clock synchronization to Wed 2026-10-07 09:20:07 CEST.
```

`/proc/uptime` read 771 s at 09:32:12 CEST, so the board powered on at about **09:19:21**,
and the previous boot was alive until at least **23:22:33**. Ten hours down, by hand at
both ends. Two facts come out of it:

**The RTC lost its counter across that window.** It handed the kernel
`1970-01-01T00:00:14` — fourteen seconds of its own, started at power-on. With no backup
cell fitted that is what a mains-off period should look like. Set beside the wake
measurement above, where the RTC came back holding the correct date, the two draw the
line: **the RTC keeps time on a halt with the PSU live, and loses it when the mains go.**
The halt case is the one D1 depends on and it holds. The mains case is what the backup
cell in *Consequences* is for, and it is the only exposure left.

**For 46 seconds after boot the clock was ten hours wrong.** The RTC gave the kernel the
epoch, systemd advanced the clock to the mtime of `/var/lib/systemd/timesync/clock` —
23:22:33, the end of the previous boot — and NTP corrected it at 09:20:07. It happens on
any boot that follows a power-off, it is reproducible, and it is what D8 exists for.

### What "sleep" cannot mean

There is no suspend-to-RAM on a Pi. Nothing is resumed: the board is halted, the PMIC
outputs go off, and the alarm powers it up into a **cold boot**. Every service stops, the
broker loses every retained message it did not persist, and the UI and the tunnel that
reaches it are gone for the whole window. The panel configures a **power schedule**, and
calling it sleep is a figure of speech this ADR does not design around.

### The UI cannot do any of it

`platform-ui.service` runs as its own system user, `platform-ui` (ADR 0024 D5), and
`/etc/sudoers.d/020_briefing-deploy` grants `platform-ui` nothing. Writing `wakealarm` and
calling `halt` take root, or a grant made for them. So the privileged half of this feature
is not the web process, and the question this ADR answers is not "how does the UI halt the
Pi" but "what does the UI write, and what reads it".

### A planned halt is told from an outage by the boot ledger

The retained offline wills on `home/system/{service}/status` look the same during a
planned window as during an outage, and nothing alerts on them. What does alert on a boot
is the sentinel, and it reads the reason from the boot ledger (ADR 0022). `pi-sleep`
writes its intent there immediately before it halts (ADR 0022 D3), so the next boot
resolves to `SCHEDULED_HALT`, which is silent (ADR 0022 D7), while a power loss or a crash
alerts.

### What a tick costs

Read in #580, Stage 3, on 2026-12-22, from `CPUUsageNSec` and the 15 retained boots.

- **A `pi-sleep` run costs 0.31 s of CPU**, and about 85% of it is importing the code:
  the bare interpreter starts in 0.02 s, and importing the entry module takes 0.27 s.
- **Each tick writes four journal lines**: systemd's *Starting*, *Deactivated* and
  *Finished*, and the enactor's `staying up`.
- **At every minute that is 7.4 CPU-minutes and about 5,800 journal lines a day.** With
  the minutely `pi-wifi`, the two wrote 5,055 of the 8,403 lines of the full boot of
  2026-12-19, 60%.
- **The ledger import is 24 ms of the 0.31 s**, so a per-tick trim does not pay; the rate
  does.

### A shutdown's length is not known

- **Each archived boot ends at `journal-archive`'s `ExecStop=`** (ADR 0011 D2), 0.2–0.8 s
  after the power key on the boots that ended with it. What follows that line is in no
  archive. Read in #580, Stage 3.
- **The stop timeouts bound it**: 30 s for each platform service, 60 s for
  `journal-archive`, and systemd's default of 90 s for every unit that sets none
  (`deploy/systemd/`).
- **An alarm that fires while the board is still running is consumed.** Nothing then
  wakes the board, and the power button is the only way back (D3).

## Decision

### D1 — Sleep is `halt` plus an RTC wake alarm, and the panel configures a power schedule

Measured above, and forced by the hardware. Consequences that follow from it rather than
from any choice: the window is a full outage, wake costs a 14.4 s cold boot, and the page
that configures the schedule is unreachable for exactly as long as the schedule is in
effect.

### D2 — The UI writes the schedule; its own resident unit enacts it at every minute

`platform-ui` gains **no sudo**. One unit ships in `deploy/systemd/`, installed by
`install.sh` like the others:

- `pi-sleep.service` — `Type=notify`, enabled into `home-monitoring.target`, runs as the
  system user `pi-sleep`, and is the only code in this repository that writes
  `wakealarm` or calls `halt`. Two `ExecStartPre=+` lines hand it `wakealarm`, group
  `pi-sleep`, mode `0664`, on every start, and polkit grants that user `halt` and nothing
  else (ADR 0038 D2).
- **It ticks once at start and then one second after every whole minute**, re-reading the
  schedule each time, so a change made in the panel needs no reload, no signal and no
  privileged write path back into systemd.
- **A tick never ends the loop.** A clock not yet synchronised, an unreadable schedule, a
  refused alarm write or a refused halt each come out as a decision to stay up, and the
  next minute tries again.
- **It logs a decision only when it changes**, so a night of staying up is one line.
- `WatchdogSec=180`, `Restart=on-failure` and a start limit, like every long-running
  platform unit; the sentinel counts its restarts (`sentinel.restarts.WATCHED`).

One process costs one interpreter start a boot instead of 288 a day, and a few journal
lines a boot instead of about 1,150 a day (*What a tick costs*). The resident loop was
rejected under #771 only because it would have run as root; since ADR 0038 D2 it holds no
standing privilege beyond the alarm file and the halt grant. The sudoers additions are
install-time only and take the shape `BRIEFING_UNIT` and `BRIEFING_CTL` already have —
install the unit file, `daemon-reload`, `reenable` and `restart` it (D9). **No new verb
runs at runtime through `sudo`**, because the enactor holds its two privileges through its
own unit and polkit.

What the rate costs, on a board that halts at night:

- **A halt starts about one second into a window**, at the tick that follows its opening.
- **A stale alarm is cleared within a minute after the clock synchronises**, at the first
  tick that may act (D3, D8).
- **A window is never skipped.** D11 refuses one too short for the first tick inside it to
  leave the lead ahead.
- **A start inside an open window halts the board at once**, a boot or a deploy alike; the
  timer it replaces did the same up to five minutes later. `install.sh` restarts the unit
  after every other one for that reason.

### D3 — The enactor sets the alarm first, reads it back, and refuses to halt if it did not take

In one step, in this order: compute the next wake, write it to `wakealarm`, read
`wakealarm` back, and halt **only** if what comes back is the value written and is in the
future. Otherwise log, leave the host up, and do nothing.

This is the one ordering that matters, because the two failure modes are not symmetrical.
A missed halt costs nothing — the Pi stays up and the next tick tries again. A halt whose
alarm did not take is the only outcome the schedule cannot recover from: the board sits in
the low-power state until a person presses the power button.

**The alarm is written as a UTC epoch**, because `RTC in local TZ: no` and the sysfs file
takes seconds since the epoch. A local-time value would be wrong by the UTC offset — two
hours in summer here — which is the kind of mistake that is invisible until October.

**A stale alarm is cleared on every tick that stays up.** `pi-sleep.service` runs after a
wake as well, and an alarm left over from a previous cycle would power the board up again
after it had been shut down on purpose.

**And it refuses on an implausible clock.** The RTC can hand the kernel the epoch,
measured above, after which systemd advances the clock to the mtime of
`/var/lib/systemd/timesync/clock` — roughly *the moment of the last halt*. A window
evaluated against that value is answering "is it night?" with last night's answer. D8 is
the rule that follows from it.

### D4 — A window that would sleep through a time in `[sleep] awake_at` is refused, by both halves

`[sleep] awake_at` in `config.toml` lists the times the Pi stays awake for (ADR 0040,
D8). A window in effect at one of them makes whatever runs then vanish with no error
anywhere; for the briefing add-on that is its briefing. So the schedule is validated
against each of those times plus a wake margin, and it is validated **twice**: in the
panel, where it is a form error a person can read, and in the enactor, which refuses to
halt into such a window whatever the file says. The enactor's copy is the one that counts
— it is the half that cannot be reached by forging an identity.

The margin is **10 minutes**, against a boot measured at 14.4 s and 19.0 s on two days.
The slack is not for systemd; it is for NTP to resynchronise — 46 s of it, measured — and
for the add-on to reach the point where it can run.

**An empty or absent `awake_at` protects no time, and the Pi sleeps whenever a window says
so.** A `config.toml` that cannot be read, or a `[sleep]` table that fails validation,
keeps the Pi up instead: the enactor cannot tell what it would sleep through.

**An add-on that runs at a time checks in its own `check-config` that the time is in
`awake_at`**, as the briefing agent does for `[briefing] send_at`. Core reads no add-on's
table, so the list is the one place the two meet.

⚠️ **The times are read from the configuration, never written into this design.**
`config.example.toml` has `awake_at = ["06:45"]` for its `send_at = "06:45"`, and that is
the number used for illustration throughout, but it is the example value and not a
measured one. Both halves of the validation read the live list, so a different one costs
nothing — but an implementation that hard-codes `06:45` is wrong.

### D5 — ADR 0005 D7 is amended: the UI may write a future schedule, and may not halt

D7 accepted a forgeable `Tailscale-User-Login` header on the ground that "the set a
forgery buys is exactly the set the UI is permitted to do, which is currently nothing".
This decision makes that set non-empty, so the ground has to be restated rather than
inherited.

**What a forged header buys, precisely:** the ability to write a future, bounded power
schedule — not to halt the host now, not to set an arbitrary alarm, and not to reach any
privileged verb. Every bound in D3, D4 and D11 is enforced by the enactor, which runs
as `pi-sleep` from a file in `production` and reads nothing a web request can influence
except the schedule itself.

**Only `platform-ui` can write the schedule file.** It lives in `platform-ui`'s state
directory, which no other unit can write (ADR 0024 D5); `pi-sleep` reads it through
`SupplementaryGroups=platform-ui`. Any other local account reaches the schedule only the
way a request does, through a forged header and the panel's own validation.

**Why that is accepted.** The realistic forger is an add-on's user, such as `briefing`,
which ADR 0005 D7 names as the account worth worrying about because it runs the agent
across mail, Telegram and LLM output. A compromised add-on user **is** that add-on: it can
already stop the add-on's work by simply not doing it. The marginal gain from the schedule
is that the outage becomes the host rather than the add-on, recoverable with a button
press, and bounded by D4 to a window that cannot swallow a time in `[sleep] awake_at`.
That list is in `config.toml`, which comes with a deploy and which no request writes.
Since ADR 0024 D5 that gain comes only through the panel, so a schedule the panel would
refuse is out of an add-on user's reach even before the enactor refuses it. That is a real
escalation and a small one, and it is stated here rather than bounded away.

**Reopen D5 if** the panel gains a "sleep now" action, or any action that takes effect
without a schedule — that converts a future, validated write into an immediate privileged
one, and the comparison above stops holding. Reopen it also if a second non-platform
account appears on the Pi, which is already D7's own reopen condition.

### D6 — The schedule is runtime state under `layout(profile).state`, and absence means never sleep

One file, `sleep-schedule.json`, in `platform-ui`'s state directory as
`home_platform.profile.layout` gives it for the profile — `/var/lib/platform-ui/` in
production, never a literal path, per architecture rule 5. It is parsed into a pydantic
model at the boundary with an explicit allowlist of fields, types and bounds, and a
`ValidationError` never reaches a message anyone reads (`validation.complaints`).

ADR 0004 D2 wants the Pi derivable from the tip of `production` plus
`docs/MANUAL_STEPS.md`, and a window typed into a web form is in no git history. It is
accepted on the same footing as `state.db`, with one property that makes it safer than the
precedent: **a missing or unparseable file means never sleep.** The derivable default is
the inert one, so a Pi restored from `production` alone never halts.

### D7 — The page renders the next transition from the schedule, and no new bus topic is added

A retained "sleeping until 06:30" message would not work: the broker dies with the host,
so the message cannot outlive the thing it explains. The schedule file does outlive it, so
the panel and the index page compute the next transition from the file, and
`bus/contracts.py` gains nothing.

The retained offline wills still look like an outage during a planned window. What tells
the two apart is the boot ledger: the enactor's intent makes the next boot a
`SCHEDULED_HALT`, which the sentinel's boot alert leaves silent (ADR 0022 D3, D7).
Anything that alerts on a service going offline reads the ledger, never the wills.

### D8 — The enactor does nothing until the clock is synchronised

Each tick of `pi-sleep.service` reads the synchronisation state before anything else and
acts on nothing unless the clock is synchronised. Without it the feature has a failure
mode that strands the installation.

The measured sequence on this Pi, after a mains-off period: the RTC hands the kernel
`1970-01-01T00:00:14`, systemd advances the clock to the timestamp file's mtime —
**23:22:33, the previous halt** — and NTP corrects it 46 s later. A tick inside those 46 s
asks whether 23:22 falls inside the sleep window, and for any plausible night schedule the
answer is yes. The enactor arms an alarm and halts, seconds after waking. If the alarm
does not survive the halt the board stays down; if it does, the cycle repeats at every
boot. Either way the panel that would correct the schedule is behind the host that is now
off.

The gate is needed on a *good* clock too. On the observed RTC wake the clock was correct
from the moment the kernel started, because the RTC had kept it — and `timedatectl` still
reported `System clock synchronized: no` until uptime **51 s**. The flag tracks whether a
time source has been confirmed, not whether the reading looks sane, so the enactor is
blind for about a minute after every wake whatever the RTC did. The sampler shares the
same gate, `clock.synchronised` (ADR 0021 D5).

So the order inside one tick is: clock synchronised, schedule parsed, window evaluated,
awake times protected (D4), wake far enough away (D11), alarm written, alarm read back,
halt.
Every step short-circuits to "stay up", which is the only safe default — D6 already makes
the inert default the derivable one. ⚠️ That includes the case where NTP never comes back:
with no reachable time source the flag stays `no` and **the board simply never sleeps**,
losing the power saving and nothing else. That is the correct failure and it is
deliberate, so an implementation must not add a fallback that treats a plausible-looking
RTC reading as good enough — D3's clock check is a second guard, never a substitute for
this one.

### D9 — The allowlist grants `halt` to nobody, and `pi-sleep.service` only two verbs

Both documented commands — the `wakealarm` write and `halt` — stay interactive `sudo` at
the keyboard. The measurement the write was once granted for is recorded under *The wake is
observed*, and `pi-sleep` writes the alarm through its own unit (ADR 0038 D2).

**`halt` is granted to nobody, and a test keeps it that way.** Three reasons, heaviest
first:

- **It is the one verb within this repository's reach whose failure is not recoverable
  over the network.** Everything in the Pi skill's **Change** set self-recovers — a bad
  `restart` leaves a unit to diagnose and a host that answers. A halt leaves nothing to
  ask: the recovery path is a finger on a button in one specific room.
- **Production never needs it.** D2 gives the enactor `halt` through polkit, as
  `pi-sleep`, a `nologin` user only systemd starts and as whom `michi` may run only `true`
  and `test` (ADR 0038 D4). The entry would exist only so that an SSH session — or an
  agent holding that key — can turn the platform off without being asked for a password.
- **It would widen D5 on its own.** What carries D5 is that a forgery buys a *future,
  validated* write. A passwordless `halt` anywhere on the box moves the honest answer
  toward "immediate", and the grant would outlive the reasoning that let it in.

**`reenable` and `restart` of `pi-sleep.service` are granted to `michi`, and no other verb
on it.** They are the two `install.sh` uses (D2). A restart inside an open window halts
the board, but only through the enactor's own order of a tick: a synchronised clock, a
window in the stored schedule, the awake times protected (D4), the lead ahead (D11) and an
alarm read back (D3). It buys no halt the schedule does not already call for, and a
restart outside a window does nothing at all.

`tests/test_install_allowlist.py` asserts that no power-off verb — `halt`, `poweroff`,
`reboot`, `shutdown`, or `systemctl` carrying any of them — appears in the documented file
for either principal, and that `pi-sleep.service` takes `reenable` and `restart` alone.
The decision is a mechanism and not a sentence, because the next agent to edit the
allowlist is not guaranteed to have read this ADR first.

### D10 — `check-config` reads the schedule itself, names what it cannot read, and still exits 0

`pi-sleep check-config` once rendered the stored schedule through the same `loaded()` the
enactor uses, which swallows a failed read and returns an empty `Schedule()` — D6's inert
default, correct where it lives. So **a file that could not be read and a file with no
window in it printed the same line**, `window      none — the host never sleeps`, and the
reason survived only as an `info` log line beside it.

On this host that is not a cosmetic difference. `install.sh` runs this check as the
**operator**, and `sleep-schedule.json` belongs to `platform-ui` in a directory of mode
`0750`: the read fails with `[Errno 13] Permission denied` every time, not intermittently.
With a window configured, the installer's own validation printed the opposite of the
truth. Measured on 2026-10-09: the window written at 20:30 halted the board at 20:40:00
and woke it at 20:47:14, and at 21:19 that same file was unreadable to the operator.

**The operator-facing caller reads through `read()` and reports the `ScheduleError`.** An
absent file is told apart from an unreadable one by `ScheduleMissingError`, raised on
`FileNotFoundError` alone — because D6 makes absence a legitimate *never sleep*, while
everything else is a thing nobody knows. `loaded()` keeps its swallow unchanged: an
unreadable schedule must never halt the board, which is D3's arm-then-read-back reasoning
one level up, and the enactor is the caller that reasoning is for.

**It exits 0, and `install.sh` goes on installing.** The enactor reads the file correctly
through `platform-ui`'s group and the board does sleep and wake, so nothing about the
release is wrong; the schedule is `platform-ui`'s runtime state and is in no release at
all (D6). A validation step that refused to install because the *operator* lacks a read on
a service user's state would be a new way to break a deploy on a healthy host, and the
cheapest way out of it would be widening who may read platform state — the opposite of
what `docs/SECURITY.md` asks for. What keeps the exit code is what the release can
actually be wrong about: `[sleep] awake_at` unreadable in `config.toml`, and a window
that covers one of its times (D4). Both come out of the file the operator is installing
and both are already `2`.

**Revisit if** that validation ever runs as `platform-ui` rather than as the operator.
Then an unreadable schedule is a broken release rather than a reader without a key, and it
should stop a deploy.

### D11 — The enactor halts only with the wake at least five minutes away, and a window lasts at least six

The enactor stays up when the wake is less than **5 minutes** away, as one more
short-circuit in D8's order of a tick, logged as its own decision. The schedule refuses a
window shorter than **6 minutes**, in the panel and at the boundary model, so the panel
reports it as a form error.

The lead is for the shutdown. An alarm that fires before the board is off is consumed
while it still runs, and only the power button brings it back (*Context*). The shutdown's
length cannot be read from the archive, so the lead is sized against the stop timeouts
instead: five minutes is more than three times the longest any one unit may take, 90 s.

The minimum window is the lead plus one tick, `sleep.schedule.SHORTEST`. Windows are set
to the minute and the first tick inside one lands a second after it opens (D2), so any
window of six minutes or more meets a tick with the wake still at least five minutes
ahead, and no accepted window is skipped. A window shorter than that would be accepted by
the panel and then never enacted.

## Consequences

**`install.sh`, the sudoers allowlist and `docs/MANUAL_STEPS.md` change together**, as
they already must — `tests/test_install_allowlist.py` compares the script's argument
vectors against the documented file token by token, so a unit install appears in both or
CI fails.

**The RTC backup cell is insurance against a mains cut, and nothing more.** The RTC kept
correct time across the observed halt, and came up at the epoch after a ten-hour mains-off
window. So the cell is not needed for D1 to work — it is needed so that a power cut inside
a sleep window does not leave the board down with nothing to wake it. Fitting the official
coin cell and setting `dtparam=rtc_bbat_vchg=3000000` stays in `docs/MANUAL_STEPS.md` as a
standing recommendation.

**Every wake starts with an empty live journal, and the archive keeps the boot before
it.** `Storage=volatile` is the vendor default here. ADR 0011 archives the journal at
every orderly shutdown, which includes the enactor's `systemctl halt`, so the log views
read the boot that halted from the archive.

**The power button is the recovery path**, and it works regardless of `WAKE_ON_GPIO` on a
Pi 5. Worth writing down because `WAKE_ON_GPIO=0` reads like it disables exactly that.

**Nothing in the agent track is touched.** The agent does not learn about sleeping; it is
stopped and started by the host coming and going, which is what systemd already handles.

**A sleep window starts about a second late.** The halt waits for the first tick inside
the window (D2), and the wake is the configured end.

**A window under six minutes cannot be set** (D11). On a board that halts at night, no
useful window is that short.

**The sentinel reports `pi-sleep.service` restarting on its own**, as it does every
long-running unit (D2). Nothing reports a loop that is running and has stopped deciding;
the watchdog restarts one whose event loop has stalled.

**Retiring `pi-sleep.timer` is a manual step on the Pi**, once, after the first promotion
that ships the loop: no sudoers verb on the timer survives it. Until then the old timer
starts a unit that is already running, which does nothing.

**The procedure and the numbers of the observed wake are in `docs/MANUAL_STEPS.md`**, so
the next person can repeat it rather than re-derive it, with `sudo` at the keyboard (D9).

## Alternatives considered

**A timer every five minutes**, `pi-sleep.timer` with `OnCalendar=*:0/5` starting a
oneshot, as shipped under #771. Rejected under #797: 288 interpreter starts and about
1,150 journal lines a day, a halt up to five minutes into a window, and a minimum window
twice the lead, against one process that holds no standing privilege since ADR 0038 D2.
**Revisit if** `pi-sleep` runs as root again, or the loop's memory comes to matter on
the board.

**The minutely timer**, `OnCalendar=*:0/1`, as first shipped. Rejected under #771: 1,440
starts a day at 0.31 s of CPU each, 7.4 CPU-minutes and about 5,800 journal lines a day.
The resident loop reaches the same minute for one start a boot. **Revisit if** the loop
is withdrawn and a halt within a minute of a window's start matters again.

**A timer armed at the next transition**, re-armed by a `.path` unit on
`sleep-schedule.json`. Rejected under #771: it needs `systemd-run` from root at runtime
and two more units. The resident loop starts a halt within a second of the window
opening with neither. **Revisit if** a long-running process on the board is ruled out.

**Arming the wake later instead of staying up** when it is too close — at least the lead
from now. Rejected in D11: it wakes the board after the time the operator set, and can
push the wake into D4's margin before an awake time. Staying up is the inert answer, as in
D8. **Revisit if** windows are routinely entered late enough that the lead skips them,
which D11's minimum window rules out today.

**A minimum window equal to the lead.** Rejected in D11: a window of exactly five minutes
would pass the panel and then, with the first tick a second into it, never leave the lead
ahead. **Never**, while a tick lands after a window opens.

**Sizing the lead from a measured shutdown.** Not possible from what the Pi keeps: each
archived boot ends at `journal-archive`'s `ExecStop=`. **Revisit if** a halt is witnessed
live and timed to power-off, or a shutdown is ever measured near two and a half minutes,
half the lead.

**Exiting 2 when `check-config` cannot read the schedule**, so a deploy stops on it.
Rejected in D10: on this host the operator can never read that file, so every deploy after
the first configured window would fail at a step that proves nothing, and the obvious way
out would be loosening the file's mode. **Revisit if** the validation runs as
`platform-ui`.

**Letting the operator read the schedule** — `chmod` on the file, or the operator in group
`platform-ui` — so that `check-config` has nothing to report. Rejected under #289: it
widens who can read platform state in order to improve a message, and the message was the
thing that was wrong. The schedule is not a secret, but the precedent is the whole
argument against it.

**A Telegram tap gate on every schedule change**, the way `docs/SECURITY.md`, *The send
gate*, gates a send. It is the strongest answer to D5: a forged header would get the owner
a prompt instead of a power-off. Rejected for now because the Telegram conversation
adapter lives in `briefing_agent`, and architecture rule 7 forbids a service importing an
agent — so the gate costs lifting conversation handling into a shared module, which is a
larger change than the feature it would protect. **Revisit if** D5 is reopened by a "sleep
now" action, where the comparison that carries D5 no longer applies.

**New sudoers entries so the UI can halt directly.** Rejected under D2: it hands the web
process the privilege instead of keeping it in the enactor's unit shipped in `production`,
and it makes the forgery in D5 buy an immediate halt rather than a validated future one.
It is also more code, not less — the validation in D4 would have to be trusted on the side
that can be lied to.

**`rtcwake` instead of writing `wakealarm` directly.** Not installed, and installing it
adds a package to a device whose state is supposed to be derivable from `production`. The
sysfs write is what the official documentation uses and is two lines of Python.

**A `systemd` suspend target.** There is nothing to suspend to on a Pi — see D1. Not a
rejected option so much as a non-existent one, recorded because it is the first thing
anybody looks for.

**Letting the panel configure arbitrary `shutdown` times with no wake.** Rejected: a halt
with no alarm is the one state the schedule cannot leave on its own (D3), so it is not
offered as a setting.

**Granting the operator a passwordless `sudo halt`** so that an agent could repeat the
wake measurement unattended. Rejected in D9, where the reasoning is. **Revisit if**
something outside this room can power the board back on — a network-controlled socket on
the PSU would do it, and would change the answer by removing the irrecoverable case rather
than by accepting it.

## Follow-ups

1. #784: start `pi-sleep` every five minutes, allow it fifteen in `LIMITS`, stay up
   with the wake under five minutes away, refuse a window under ten, and say "every five
   minutes" wherever the docs say "every minute" of it (D2, D11).
2. #797: run `pi-sleep` as a resident loop, retire `pi-sleep.timer`, grant
   `pi-sleep.service` `reenable` and `restart`, and refuse a window under six (D2, D9,
   D11).
