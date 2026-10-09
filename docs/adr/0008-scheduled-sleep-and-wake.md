# 8. Scheduled sleep is a halt plus an RTC alarm, enacted by root and only configured by the UI

- **Status:** Accepted
- **Date:** 2026-10-06, revised and accepted 2026-10-07, D10 added 2026-10-09 under #289
- **Issue:** #18
- **Supersedes:** nothing. **Amends ADR 0005 D7**, which named its own reopen condition —
  "the UI gains any privileged action" — and this is the first one.

## Context

#18 asks for a panel that sets "when it shoud be active", on the strength of "my raspery is
able to sleep". Both halves needed checking before anything was designed, because the
issue's only pointer is a repository `AGENTS.md` forbids reading, and because two facts
about this Pi that lived in tracked files turned out to be false the first time anybody
looked (ADR 0004, *Context*).

Everything below was measured on the Pi on 2026-10-06 and re-read on 2026-10-07, after
`scripts/pi_preflight.py` passed checks 1–7 on both days. The probes were read-only: nothing
was written, installed or removed.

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
| Boots in the journal | **one**, and always one — a volatile journal starts empty at every boot |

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

Measured on **2026-10-07 at 21:34:34 CEST**, with the alarm armed by hand, the PSU connected and
switched on throughout, and nobody touching the board. `+120` was written to the alarm file and
read back as the absolute epoch `1791401674`, so the driver resolved the relative form itself:

| What | Measured |
|---|---|
| Alarm armed, read back | `1791401674` = 21:34:34 CEST, from `+120` |
| Kernel start after the alarm fired | **~12.6 s** — bootloader and firmware, before `/proc/uptime` begins |
| Boot | `1.710s` kernel + `12.435s` userspace = **14.146 s** |
| `ssh` answering | **29 s** after the alarm epoch |
| Clock reporting synchronised | uptime **51 s**, so ~64 s after the alarm |
| RTC across the halt | **kept counting** — `rtc_date: 2026-10-07`, correct on return |
| Alarm afterwards | `alarm_IRQ: no`, `alrm_pending: no`, `wakealarm` empty — fired and cleared |

So **D1 works on this board as documented**, the alarm clears itself, and the whole wake costs
about a minute from fired alarm to a host that can send. The third cold-boot figure also lands
inside the spread already in the table above.

Two things that are *not* established. The commands had also been run by hand about three months
earlier and were accepted then; that earlier run is what this ADR previously leaned on, and on
its own it proved only that the commands are permitted and parse — the wake itself was unobserved
until the measurement above. And this is **one** observation, on one firmware, with one alarm
120 s out. It is enough to accept D1 and not enough to call the mechanism characterised; D3 exists
because an alarm that silently fails to take is the one unrecoverable state.

The overnight power cycle of 2026-10-06 is **not** evidence either way, and an earlier draft of
this ADR read it as a failed wake. It was an operator restart with no alarm armed. It is kept
here because it measures the opposite case — mains off rather than halted. What the records show,
read on 2026-10-07:

```
kernel: rpi-rtc soc@107c000000:rpi_rtc: setting system clock to 1970-01-01T00:00:14 UTC (14)
systemd[1]: System time advanced to timestamp on /var/lib/systemd/timesync/clock: Tue 2026-10-06 23:22:33 CEST
systemd-timesyncd[381]: Timed out waiting for reply from … (2.debian.pool.ntp.org).
systemd-timesyncd[381]: Initial clock synchronization to Wed 2026-10-07 09:20:07 CEST.
```

`/proc/uptime` read 771 s at 09:32:12 CEST, so the board powered on at about **09:19:21**, and
the previous boot was alive until at least **23:22:33**. Ten hours down, by hand at both ends.
Nothing was armed, so nothing failed.

Two facts do come out of it, and they are the useful part:

**The RTC lost its counter across that window.** It handed the kernel
`1970-01-01T00:00:14` — fourteen seconds of its own, started at power-on. With no backup cell
fitted that is exactly what a mains-off period should look like, so it is consistent with the
board having been switched off at the wall rather than merely halted. Set beside the wake
measurement above, where the RTC came back holding the correct date, the two together draw the
line precisely: **the RTC keeps time on a halt with the PSU live, and loses it when the mains
go.** The halt case is the one D1 depends on and it holds. The mains case is what the backup cell
in *Consequences* is for, and it is the only exposure left.

**For 46 seconds after boot the clock was ten hours wrong.** The RTC gave the kernel the epoch,
systemd advanced the clock to the mtime of `/var/lib/systemd/timesync/clock` — 23:22:33, the end
of the previous boot — and NTP corrected it at 09:20:07. This one needs no further measurement:
it happens on any boot that follows a power-off, it is reproducible, and it is what D8 exists
for.

### What "sleep" cannot mean

There is no suspend-to-RAM on a Pi. Nothing is resumed: the board is halted, the PMIC
outputs go off, and the alarm powers it up into a **cold boot**. Every service stops, the
broker loses every retained message it did not persist, and the UI and the tunnel that
reaches it are gone for the whole window. The panel configures a **power schedule**, and
calling it sleep is a figure of speech this ADR does not design around.

### The UI cannot do any of it

`platform-ui.service` runs as `briefing`. `/etc/sudoers.d/020_briefing-deploy` grants
`briefing` **nothing at all** — the only line that mentions it is
`michi ALL=(briefing) NOPASSWD: /usr/bin/true, /usr/bin/test`, which is the operator asking
the kernel a question *as* that account, not a grant to it. Writing `wakealarm` and calling
`halt` are root. So the privileged half of this feature is not the web process, and the
question the ADR has to answer is not "how does the UI halt the Pi" but "what does the UI
write, and what reads it".

### Nothing alerts on a service going offline — today

`NotifierService` subscribes to `TELEGRAM_NOTIFICATIONS` and relays explicit
`Notification` messages. Nothing subscribes to `ALL_SERVICE_STATUS` in order to raise an
alert, so a planned halt will not page anybody. It will, however, leave the retained
offline wills on `home/system/{service}/status` looking exactly like an outage, which is a
cosmetic problem now and a false alarm the day something watches that topic.

## Decision

### D1 — Sleep is `halt` plus an RTC wake alarm, and the panel configures a power schedule

Measured above, and forced by the hardware. Consequences that follow from it rather than
from any choice: the window is a full outage, wake costs a 14.4 s cold boot, and the page
that configures the schedule is unreachable for exactly as long as the schedule is in
effect.

### D2 — The UI writes the schedule; a root unit is the only thing that enacts it

`briefing` gains **no sudo**. Two units ship in `deploy/systemd/`, installed by
`install.sh` like the three that are already there:

- `pi-sleep.service` — `Type=oneshot`, runs as root, reads the schedule, and is the only
  code in this repository that writes `wakealarm` or calls `halt`.
- `pi-sleep.timer` — `OnCalendar=*:0/1`, so the enactor re-reads the schedule every minute
  and a change made in the panel needs no reload, no signal and no privileged write path
  back into systemd.

A minutely root oneshot is the cheapest mechanism that is also correct under editing: the
schedule can change between two ticks and the next tick simply reads the new one. The
sudoers additions are install-time only and take the shape `BRIEFING_UNIT` and
`BRIEFING_CTL` already have — install the two unit files, `daemon-reload`, enable and start
the timer. **No new verb runs at runtime through `sudo`**, because the enactor *is* root.

### D3 — The enactor sets the alarm first, reads it back, and refuses to halt if it did not take

In one step, in this order: compute the next wake, write it to `wakealarm`, read `wakealarm`
back, and halt **only** if what comes back is the value written and is in the future.
Otherwise log, leave the host up, and do nothing.

This is the one ordering that matters, because the two failure modes are not symmetrical. A
missed halt costs nothing — the Pi stays up and the next tick tries again. A halt whose
alarm did not take is the only outcome the schedule cannot recover from: the board sits in
the low-power state until a person presses the power button.

**The alarm is written as a UTC epoch**, because `RTC in local TZ: no` and the sysfs file
takes seconds since the epoch. A local-time value would be wrong by the UTC offset — two
hours in summer here — which is the kind of mistake that is invisible until October.

**A stale alarm is cleared at boot.** `pi-sleep.service` runs on wake as well, and an alarm
left over from a previous cycle would power the board up again after it had been shut down
on purpose.

**And it refuses on an implausible clock.** The RTC can hand the kernel the epoch, measured
above, after which systemd advances the clock to the mtime of
`/var/lib/systemd/timesync/clock` — roughly *the moment of the last halt*. A window evaluated
against that value is answering "is it night?" with last night's answer. D8 is the rule that
follows from it.

### D4 — A window that would sleep through the briefing is refused, by both halves

A window that is in effect at the minute the briefing is sent makes the only thing this
platform produces vanish with no error anywhere. So the schedule is validated against
`send_at` plus a wake margin, and it is validated **twice**: in the panel, where it is a form
error a person can read, and in the enactor, which refuses to halt into such a window whatever
the file says. The enactor's copy is the one that counts — it is the half that cannot be
reached by forging an identity.

The margin is **10 minutes**, against a boot measured at 14.4 s and 19.0 s on two days. The
slack is not for systemd; it is for NTP to resynchronise — 46 s of it, measured — and for the
agent to reach the point where it can send.

⚠️ **The send time itself is read from the configuration, never written into this design.**
`config.example.toml` has `send_at = "06:45"` and that is the number used for illustration
throughout, but it is the example value and not a measured one: the Pi's real `config.toml` is
not in the observe set of `.claude/skills/using-the-raspberry-pi/SKILL.md`, and the agent logs
the timezone it resolved but not the send time, so this session could not confirm what the Pi
actually sends at. Both halves of the validation read the live value, so a different one costs
nothing — but an implementation that hard-codes `06:45` is wrong.

### D5 — ADR 0005 D7 is amended: the UI may write a future schedule, and may not halt

D7 accepted a forgeable `Tailscale-User-Login` header on the ground that "the set a forgery
buys is exactly the set the UI is permitted to do, which is currently nothing". This issue
makes that set non-empty, so the ground has to be restated rather than inherited.

**What a forged header buys, precisely:** the ability to write a future, bounded power
schedule — not to halt the host now, not to set an arbitrary alarm, and not to reach any
privileged verb. Every bound in D3 and D4 is enforced by the enactor, which runs as root
from a file in `production` and reads nothing a web request can influence except the
schedule itself.

**Why that is accepted.** The realistic principal is `briefing`, which is the account D7
already identifies as the one worth worrying about, because it runs the agent across mail,
Telegram and LLM output. A compromised `briefing` **is** the agent: it can already stop the
briefing from happening by simply not doing its job. The marginal gain from the schedule is
that the outage becomes the host rather than the agent, recoverable with a button press,
and bounded by D4 to a window that cannot swallow the briefing. That is a real escalation
and a small one, and it is stated here rather than bounded away.

**Reopen D5 if** the panel gains a "sleep now" action, or any action that takes effect
without a schedule — that converts a future, validated write into an immediate privileged
one, and the comparison above stops holding. Reopen it also if a second non-platform
account appears on the Pi, which is already D7's own reopen condition.

### D6 — The schedule is runtime state under `layout(profile).state`, and absence means never sleep

One file, `sleep-schedule.json`, in the directory `home_platform.profile.layout` gives for
the profile — never a literal path, per architecture rule 5. It is parsed into a pydantic
model at the boundary with an explicit allowlist of fields, types and bounds, and a
`ValidationError` never reaches a message anyone reads (`validation.complaints`).

ADR 0004 D2 wants the Pi derivable from the tip of `production` plus
`docs/MANUAL_STEPS.md`, and a window typed into a web form is in no git history. It is
accepted on the same footing as `state.db`, with one property that makes it safer than the
precedent: **a missing or unparseable file means never sleep.** The derivable default is
the inert one, so a Pi restored from `production` alone behaves exactly as it does today.

### D7 — The page renders the next transition from the schedule, and no new bus topic is added

The obvious instinct is a retained "sleeping until 06:30" message so the status board can
tell a planned halt from a crash. It does not work: the broker dies with the host, so the
message cannot outlive the thing it explains. The schedule file does outlive it, so the
panel and the index page compute the next transition from the file, and
`bus/contracts.py` gains nothing.

The retained offline wills still look like an outage during a planned window. Nothing
alerts on them today, so the cost is cosmetic — and whoever adds offline alerting has to
read the schedule before paging, which is written down here because it is invisible until
that day.

### D8 — The enactor does nothing until the clock is synchronised

`pi-sleep.service` reads the synchronisation state before anything else and exits without acting
unless the clock is synchronised. This is not a refinement; without it the feature has a failure
mode that strands the installation.

The measured sequence on this Pi, after a mains-off period: the RTC hands the kernel
`1970-01-01T00:00:14`, systemd advances the clock to the timestamp file's mtime — **23:22:33, the
previous halt** — and NTP corrects it 46 s later. A minutely timer firing inside those 46 s asks
whether 23:22 falls inside the sleep window, and for any plausible night schedule the answer is
yes. The enactor arms an alarm and halts, seconds after waking. If the alarm does not survive the
halt the board stays down; if it does, the cycle repeats at every boot. Either way the panel that
would correct the schedule is behind the host that is now off.

The gate is needed on a *good* clock too, and that is the less obvious half. On the observed RTC
wake the clock was correct from the moment the kernel started, because the RTC had kept it — and
`timedatectl` still reported `System clock synchronized: no` until uptime **51 s**. The flag
tracks whether a time source has been confirmed, not whether the reading looks sane, so the
enactor is blind for about a minute after every wake whatever the RTC did.

So the order inside one tick is: clock synchronised, schedule parsed, window evaluated, alarm
written, alarm read back, halt. Every step short-circuits to "stay up", which is the only safe
default — D6 already makes the inert default the derivable one. ⚠️ That includes the case where
NTP never comes back: with no reachable time source the flag stays `no` and **the board simply
never sleeps**, losing the power saving and nothing else. That is the correct failure and it is
deliberate, so an implementation must not add a fallback that treats a plausible-looking RTC
reading as good enough — D3's clock check is a second guard, never a substitute for this one.

### D9 — A pinned `wakealarm` write joins the allowlist; `halt` never does

Raised while this ADR was open: both documented commands have been run by hand and accepted, so
should both become passwordless? They are not the same kind of thing, and the answer differs —
and note that "accepted" is all that hand-run established, per the section above.

**`/usr/bin/tee /sys/class/rtc/rtc0/wakealarm` is granted** to `michi`, as root, pinned to that
one path. It is the half that diagnoses without committing anything: arm an alarm, read it back,
clear it with a `0`, and find out whether this RTC holds a value across a power-off at all —
which is precisely the question left open above. Its blast radius is one sysfs file whose driver
takes an integer and rejects everything else, and a `0` undoes it. `install.sh` does not use it
and it is no part of the deploy path: it is there so the open measurement stops needing a person
at a keyboard.

**`halt` is granted to nobody, and a test keeps it that way.** Three reasons, heaviest first:

- **It is the one verb within this repository's reach whose failure is not recoverable over the
  network.** Everything in the Pi skill's **Change** set self-recovers — a bad `restart` leaves
  a unit to diagnose and a host that answers. A halt leaves nothing to ask: the recovery path is
  a finger on a button in one specific room, and until the test above passes that is the *only*
  recovery path.
- **Production never needs it.** D2 puts the enactor in a root unit, and root does not consult
  sudoers. The entry would exist only so that an SSH session — or an agent holding that key —
  can turn the platform off without being asked for a password.
- **It would widen D5 on its own.** What carries D5 is that a forgery buys a *future, validated*
  write. A passwordless `halt` anywhere on the box moves the honest answer toward "immediate",
  and the grant would outlive the reasoning that let it in.

`tests/test_install_allowlist.py` asserts that no power-off verb — `halt`, `poweroff`, `reboot`,
`shutdown`, or `systemctl` carrying any of them — appears in the documented file for either
principal. The decision is a mechanism and not a sentence, because the next agent to edit the
allowlist is not guaranteed to have read this ADR first.

### D10 — `check-config` reads the schedule itself, names what it cannot read, and still exits 0

Added under #289, after the first deploy that followed a configured window.

`pi-sleep check-config` rendered the stored schedule through the same `loaded()` the enactor
uses, which swallows a failed read and returns an empty `Schedule()` — D6's inert default,
correct where it lives. So **a file that could not be read and a file with no window in it
printed the same line**, `window      none — the host never sleeps`, and the reason survived
only as an `info` log line beside it.

On this host that is not a cosmetic difference. `install.sh` runs this check as the
**operator**, and `/var/lib/briefing-agent/sleep-schedule.json` belongs to `briefing`: the read
fails with `[Errno 13] Permission denied` every single time, not intermittently. With a window
configured, the installer's own validation therefore printed the opposite of the truth.
Measured on 2026-10-09: the window written at 20:30 halted the board at 20:40:00 and woke it at
20:47:14, and at 21:19 that same file was unreadable to the operator.

**The operator-facing caller reads through `read()` and reports the `ScheduleError`.** An absent
file is told apart from an unreadable one by `ScheduleMissingError`, raised on `FileNotFoundError`
alone — because D6 makes absence a legitimate *never sleep*, while everything else is a thing
nobody knows. `loaded()` keeps its swallow unchanged: an unreadable schedule must never halt the
board, which is D3's arm-then-read-back reasoning one level up, and the enactor is the caller
that reasoning is for.

**It exits 0, and `install.sh` goes on installing.** The enactor reads the file correctly as
root and the board does sleep and wake, so nothing about the release is wrong; the schedule is
`briefing`'s runtime state and is in no release at all (D6). A validation step that refused to
install because the *operator* lacks a read on the service user's state would be a new way to
break a deploy on a healthy host, and the cheapest way out of it would be widening who may read
platform state — the opposite of what `docs/SECURITY.md` asks for. What keeps the exit code is
what the release can actually be wrong about: `[briefing] send_at` unreadable in `config.toml`,
and a window that covers the briefing (D4). Both come out of the file the operator is
installing and both are already `2`.

**Revisit if** that validation ever runs as `briefing` rather than as the operator. Then an
unreadable schedule is a broken release rather than a reader without a key, and it should stop
a deploy.

## Consequences

**`install.sh`, the sudoers allowlist and `docs/MANUAL_STEPS.md` change together**, as they
already must — `tests/test_install_allowlist.py` compares the script's argument vectors
against the documented file token by token, so the two new unit installs appear in both or
CI fails.

**The RTC backup cell is insurance against a mains cut, and nothing more.** The first draft
called it optional on the reasoning that the PSU powers the RTC through a halt, so mains loss was
the only exposure. Both halves of that are now measured and both hold: the RTC kept correct time
across the observed halt, and came up at the epoch after a ten-hour mains-off window. So the cell
is not needed for D1 to work — it is needed so that a power cut inside a sleep window does not
leave the board down with nothing to wake it. Fitting the official coin cell and setting
`dtparam=rtc_bbat_vchg=3000000` stays in `docs/MANUAL_STEPS.md` as a standing recommendation,
no longer as a prerequisite for believing this decision.

**Every wake starts with an empty journal.** `Storage=volatile` is the vendor default here, so
the log views built in ADR 0005 lose their whole history at every boot — on a sleep cycle, and
equally on an ordinary reboot today. That is a defect in the log views independent of this
feature and it is #196 rather than a fix smuggled into this one. It is also why the evidence
above had to be read from `/proc/uptime` and the timesync file, and why the observed wake had to
be witnessed live rather than reconstructed afterwards: a power cycle leaves no journal behind.

**The power button is the recovery path**, and it works regardless of `WAKE_ON_GPIO`
on a Pi 5. Worth writing down because `WAKE_ON_GPIO=0` reads like it disables exactly that.

**Nothing in the agent track is touched.** The agent does not learn about sleeping; it is
stopped and started by the host coming and going, which is what systemd already handles.

**The measurement this decision rested on has been taken, and it passed.** That is why this
ADR is `Accepted` rather than `Proposed`: the board woke itself on 2026-10-07 at 21:34:34 CEST,
29 s to a reachable host, and the alarm cleared on its own. The procedure and the numbers are in
`docs/MANUAL_STEPS.md` so the next person can repeat it rather than re-derive it, and D9 is what
makes the arming half repeatable without somebody at the keyboard.

**The allowlist entry D9 grants was not installed when that measurement was taken, and is
now.** The test ran on an interactive `sudo` with a password, which is why it needed an operator at
all; `sudo -n` answered `a password is required`, correctly, because `BRIEFING_WAKE` was not yet in
the Pi's sudoers file. It was installed later the same day — 2026-10-07 at 21:53, recorded in
`docs/MANUAL_STEPS.md` — so the next run of that measurement needs nobody at the keyboard for the
arming half. It blocked nothing in this decision either way: the enactor runs as root and never
consults the allowlist.

## Alternatives considered

**Exiting 2 when `check-config` cannot read the schedule**, so a deploy stops on it. Rejected in
D10: on this host the operator can never read that file, so every deploy after the first
configured window would fail at a step that proves nothing, and the obvious way out would be
loosening the file's mode. **Revisit if** the validation runs as `briefing`.

**Letting the operator read the schedule** — `chmod` on the file, or the operator in group
`briefing` — so that `check-config` has nothing to report. Rejected under #289: it widens who
can read platform state in order to improve a message, and the message was the thing that was
wrong. The schedule is not a secret, but the precedent is the whole argument against it.

**A Telegram tap gate on every schedule change**, the way D4 of `docs/SECURITY.md` gates a
send. It is the strongest answer to D5: a forged header would get the owner a prompt
instead of a power-off. Rejected for now because the Telegram conversation adapter lives in
`briefing_agent`, and architecture rule 7 forbids a service importing an agent — so the gate
costs lifting conversation handling into a shared module, which is a larger change than the
feature it would protect. **Revisit if** D5 is reopened by a "sleep now" action, where the
comparison that carries D5 no longer applies.

**New sudoers entries so the UI can halt directly.** Rejected under D2: it hands the web
process the privilege instead of keeping it in a root unit shipped in `production`, and it
makes the forgery in D5 buy an immediate halt rather than a validated future one. It is
also more code, not less — the validation in D4 would have to be trusted on the side that
can be lied to.

**A one-shot timer armed at the next transition** instead of a minutely tick. Cleaner in
principle, and it needs a privileged path from the panel to systemd to re-arm when the
schedule changes, which is the thing D2 exists to avoid. **Revisit if** a minutely root
oneshot ever shows up in the power or wake numbers; it has not been measured to, and the
unit does nothing but read one small file on most ticks.

**`rtcwake` instead of writing `wakealarm` directly.** Not installed, and installing it
adds a package to a device whose state is supposed to be derivable from `production`. The
sysfs write is what the official documentation uses and is two lines of Python.

**A `systemd` suspend target.** There is nothing to suspend to on a Pi — see D1. Not a
rejected option so much as a non-existent one, recorded because it is the first thing
anybody looks for.

**Letting the panel configure arbitrary `shutdown` times with no wake.** Rejected: a halt
with no alarm is the one state the schedule cannot leave on its own (D3), so it is not
offered as a setting.

**Granting the operator a passwordless `sudo halt`** so that an agent could repeat the open
measurement unattended. Rejected in D9, where the reasoning is. **Revisit if** a wake is ever
observed to work reliably *and* something outside this room can power the board back on — a
network-controlled socket on the PSU would do it, and would change the answer by removing the
irrecoverable case rather than by accepting it.
