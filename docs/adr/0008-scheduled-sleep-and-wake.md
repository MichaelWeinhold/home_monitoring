# 8. Scheduled sleep is a halt plus an RTC alarm, enacted by root and only configured by the UI

- **Status:** Proposed
- **Date:** 2026-10-06, revised 2026-10-07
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

### No wake has been observed, and the one hand-check proves less than it looks

The two documented commands were run by hand and both were accepted — `sudo` permitted them and
the driver took the write. That was **about three months before this ADR**, on a firmware and OS
state nobody recorded. It establishes that the commands are permitted and parse. It does not
establish that the board wakes, because nobody watched for the wake and no record of it survives.

The overnight power cycle of 2026-10-06 is **not** evidence either way, and an earlier draft of
this ADR read it as a failed wake. It was an operator restart with no alarm armed. What the
records actually show, read on 2026-10-07:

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
board having been switched off at the wall rather than merely halted. **What it leaves untested
is the case D1 depends on**: an alarm armed, the board halted, and the PSU live throughout. The
RTC and its alarm register share a power domain, so if the domain goes down in that case too,
D1 cannot work on this board without a cell. That is the open question, and it is one
observation away from an answer.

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

The measured sequence on this Pi: the RTC hands the kernel `1970-01-01T00:00:14`, systemd
advances the clock to the timestamp file's mtime — **23:22:33, the previous halt** — and NTP
corrects it 46 s later. A minutely timer firing inside those 46 s asks whether 23:22 falls inside
the sleep window, and for any plausible night schedule the answer is yes. The enactor arms an
alarm and halts, seconds after waking. If the alarm does not survive the halt the board stays
down; if it does, the cycle repeats at every boot. Either way the panel that would correct the
schedule is behind the host that is now off.

So the order inside one tick is: clock synchronised, schedule parsed, window evaluated, alarm
written, alarm read back, halt. Every step short-circuits to "stay up", which is the only safe
default — D6 already makes the inert default the derivable one.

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

## Consequences

**`install.sh`, the sudoers allowlist and `docs/MANUAL_STEPS.md` change together**, as they
already must — `tests/test_install_allowlist.py` compares the script's argument vectors
against the documented file token by token, so the two new unit installs appear in both or
CI fails.

**The RTC backup cell is cheap insurance against the one case that has been measured.** The
first draft called it optional on the reasoning that the PSU powers the RTC through a halt, so
mains loss was the only exposure. That reasoning is still the documented behaviour and is still
untested here — but the RTC *has* now been seen to come up at the epoch after a power-off, so
the exposure is real and observed rather than theoretical. Fitting the official coin cell and
setting `dtparam=rtc_bbat_vchg=3000000` goes in `docs/MANUAL_STEPS.md` as the first thing to try
if the wake test below fails, and as a standing recommendation if it passes: without a cell, a
mains cut inside a sleep window leaves the board down with nothing to wake it.

**Every wake starts with an empty journal.** `Storage=volatile` is the vendor default here, so
the log views built in ADR 0005 lose their whole history at every boot — on a sleep cycle, and
equally on an ordinary reboot today. That is a defect in the log views independent of this
feature and it is #196 rather than a fix smuggled into this one. It is also why the evidence
above had to be read from `/proc/uptime` and the timesync file, and why the test below cannot
use a second boot entry as its witness: a power cycle leaves no journal behind to reconstruct.

**The power button is the recovery path**, and it works regardless of `WAKE_ON_GPIO`
on a Pi 5. Worth writing down because `WAKE_ON_GPIO=0` reads like it disables exactly that.

**Nothing in the agent track is touched.** The agent does not learn about sleeping; it is
stopped and started by the host coming and going, which is what systemd already handles.

**One measurement is still open, and it is the one this decision rests on.** The commands are
proven permitted — by hand, about three months ago — and the wake itself has never been
observed. **This ADR stays `Proposed` until it is**, and the test is specific, because a vague
one has already been misread once:

1. `sudo -n /usr/bin/tee /sys/class/rtc/rtc0/wakealarm` with `+120` on stdin, then read the file
   back and confirm it holds a future epoch. D9 is what makes this half repeatable without a
   person.
2. `sudo halt`, with the PSU left connected and switched on for the whole window — that
   condition is the variable, and it is what the 2026-10-06 cycle did not control for.
3. Nobody touches the board for three minutes.
4. If it returns, read `/proc/uptime` against the wall clock to confirm the power-on time, and
   `cat /proc/driver/rtc` to confirm the alarm cleared. The journal cannot be the witness until
   #196 is decided, because it starts empty.

A return in about two minutes accepts D1. No return in five, and the cell from the item above is
the next thing to try before D1 is believed at all.

## Alternatives considered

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
