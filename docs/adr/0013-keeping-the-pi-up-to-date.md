# 13. Keeping the Pi up to date — the timer takes Debian, and a check takes the remembering

- **Status:** Accepted
- **Date:** 2026-10-10
- **Issue:** #298
- **Supersedes:** nothing. It answers the question ADR 0012 D2's #281 amendment declined —
  "Widening the origins would reopen the `+rpt` argument above, and nobody has decided
  that. Issue 298 is the research that decides it" — and leaves D2's three conditions
  standing. D2's own *Alternatives considered* names the condition that would reopen a
  blanket upgrade: "the host dropping its desktop stack under D4 group two, which would
  make the blast radius of a blanket upgrade much smaller". That condition **has** been
  met; D4 group two was applied on 2026-10-09. So this ADR is the reopening D2 asked
  for, and not a second opinion on it.
- **Amended:** 2026-10-12 under #348, by kit ADR 0010, D2. **D4's "with their output" now means
  with the output in `docs/pi-history/security-updates.md`**; `docs/MANUAL_STEPS.md` keeps
  the state the last run left.

## Context

#298 asked "what is the best way to keep the pi up to date currentlz i am not checking if
it needs them i dont have regular cheks nothing". ADR 0012 D2 had already fixed the one
urgent part of that on 2026-10-10: Debian's security suite is now installed by a timer.
Everything else was left where #298 found it.

The readings below were taken on 2026-10-10 between 11:47 and 11:53 CEST from one laptop
on the home network, with `scripts/pi_preflight.py` **7/7** immediately beforehand.
Nothing was changed. The `apt` and file reads came from ADR 0004 D2's Ask set on an
explicit yes and are recorded in `docs/MANUAL_STEPS.md`, *The 2026-10-10 update-policy
readings*.

### The three readings this ADR turns on

**One: the Raspberry Pi archive has no security suite, so there is nothing to widen *to*.**
`apt-cache policy` on the host gives it exactly one line, and `raspi.sources` exactly one
suite:

```
500 http://archive.raspberrypi.com/debian trixie/main arm64 Packages
    release o=Raspberry Pi Foundation,a=stable,n=trixie,l=Raspberry Pi Foundation,c=main
```

Debian publishes three (`trixie`, `trixie-updates`, `trixie-security`, the last labelled
`Debian-Security`); Raspberry Pi publishes one, with no security label and no security
codename. A Raspberry Pi forum moderator states the same thing from the other side —
"There are no separate security repos for 32-bit Raspberry Pi OS. The normal unattended
upgrades will pick them up" — and that security fixes reach the Raspberry Pi archive
"within a short time of them being released in the Debian Security repos". So *security
only* is not a filter that can be expressed against this archive. Automating it means
automating the kernel, the firmware and `wpasupplicant`, or nothing.

**Two: that blast radius has gone off, on this exact package, three weeks ago.**
`wpasupplicant 2:2.10-24+rpt1` dropped the SSH connection during its own `apt upgrade` and
left headless Wi-Fi-only Pis with no Wi-Fi and no DHCP lease after reboot
(RPi-Distro/repo#411, opened 2026-09-20, hotfixed in `+rpt2` on 2026-09-23). This host is
Wi-Fi-only and its fallback is the physical console — `docs/MANUAL_STEPS.md` says to be
near the board for exactly this package. The attended upgrade on 2026-10-10 took
`2:2.10-24+rpt3` and was fine. **An unattended policy over this archive would have taken
`+rpt1` on the day it landed, three days before the fix existed.** The kernel side has the
same shape and more of it: `6.18.29+rpt` locked Pi 4s off the network
(raspberrypi/linux#7371, a duplicate of the `bcmgenet` regression in #7304) and
`6.18.39+rpt` is a Wi-Fi latency regression on a Pi 3B+ (#7568). Neither is this board — a
2712 — so they are a class rather than a prediction, and the class is the point.

**Three: waiting for a person measures 209 days.** `/var/log/apt/history.log*` holds every
`apt` invocation since 2025-12-12. In that time `apt upgrade` ran **twice**:

| Date | Command |
|---|---|
| 2025-12-12 17:50 | `packagekit role='update-packages'` |
| 2026-03-15 10:59 | `apt upgrade` |
| 2026-10-10 00:12 | `apt upgrade`, the #281 catch-up |

Between the second and the third lies **209 days** with no upgrade of any kind. That is not
an estimate of how long a fix waits on a person on this host; it is the measurement. It is
also why "keep it attended and be disciplined" is not an available answer — it was the
policy, and this is its record.

### What else was measured

| Reading | Value |
|---|---|
| `apt list --upgradable` | **18**, of which **0** security and 12 `+rpt` — all `libcamera`, `pipewire` and `rpicam-apps`, the leftovers of the stack ADR 0012 D4 removed |
| `apt-get -s upgrade` | `0 upgraded, 0 newly installed, 0 to remove and 18 not upgraded` |
| `apt-mark showhold` | empty |
| `mosquitto` | `2.0.21-1` from `deb.debian.org trixie/main`, candidate the same, so it does not move — and it is Debian's, not Raspberry Pi's |
| `52home-monitoring` | as #281 wrote it: origins `Debian-Security` only, `mosquitto` blacklisted, `Automatic-Reboot "false"` |
| `unattended-upgrades.log` | **two** runs ever, 00:26:12 and 11:51:27 on 2026-10-10, both `No packages found that can be upgraded unattended` |
| `apt-daily-upgrade.timer` | `LAST Sat 2026-10-10 11:51:25`, `NEXT Sun 2026-10-11 06:13:56` |
| `/` and `/boot/firmware` | `ext4` on `/dev/mmcblk0p2`, 43G free of 58G; 432M free of 510M |
| kernels installed | `6.12.47`, `6.12.62` and `6.18.50`, all `+rpt1`, with `linux-image-rpi-2712` pointing at `6.18.50` |
| `rpi-eeprom` | package `28.33-1`; EEPROM `CURRENT Mon Dec 8 2025`, `LATEST Fri Sep 25 2026`, `RELEASE default` |
| `rpi-eeprom-update.service` | `enabled`, ran at boot, logged `Skipping automatic bootloader upgrade. current 1765222194 >= min 1746713597` and then `BOOTLOADER: up to date` |
| OS | `Debian GNU/Linux 13 (trixie)`, `VERSION_ID="13"`, point release `13.7`, running `6.18.50+rpt-rpi-2712` |

Two of those deserve naming rather than tabulating.

**The firmware service is a floor, not a catch-up.** `rpi-eeprom-update.service` is enabled
and does run, and the line it logs is a comparison against a **minimum** version, not
against the latest. `current >= min` is satisfied, so it skips — and then prints
`BOOTLOADER: up to date` while the EEPROM is nine months behind its own release branch.
Nothing on this host will ever close that gap on its own, and the one thing that looks like
it would says the opposite in its log.

**The host missed a security window today and nothing said so.** The operator powered the
Pi off by hand this morning. Its 06:26 unattended run therefore did not happen —
`apt-daily-upgrade.timer`'s stamp stayed at 2026-10-09 10:57 until systemd's `Persistent`
catch-up fired it at **11:51:25**, eighteen minutes after the host came back, in the middle
of a Saturday. Nothing was pending, so nothing was lost. The mechanism is what matters: the
window a timer misses is made up at a time nobody chose, and no reading anywhere says it
was missed. `docs/MANUAL_STEPS.md`'s claim that "the next `apt-daily-upgrade.timer` run was
at 06:26" was a `NEXT` reading, not a run; the timer's `LAST` shows it never happened.

### What was not measured, and what this ADR does not rest on

- **The package lists are from 00:12 on 2026-10-10**, eleven hours old at reading time.
  `sudo apt update` is not in the Pi's sudo allowlist and a non-interactive `ssh` has no
  terminal to type a password into, so this session could not refresh them. Every count
  above is "as the lists stood". `apt-daily.timer` refreshes them at 13:09 unattended; no
  decision below turns on a count being current to the minute.
- **`uptime -s` and the unit timestamps disagree, and this ADR does not resolve it.**
  `uptime -s` reads 2026-10-10 11:33:32 while every platform unit and `multi-user.target`
  still report starting at 00:53, inside a single boot ID whose journal has a ten-hour gap.
  The operator's account — powered off by hand — is the fact used above; the
  `/proc/uptime` arithmetic is not, and nothing here needs it.
- **Whether the EEPROM would have updated itself after the 00:26 reboot.** The boot service
  logged its skip at 00:53, after that reboot, so the answer is no and it is measured. What
  is not measured is whether `rpi-eeprom-update -a` on this board succeeds, which is D3's
  follow-up to find out rather than this ADR's to assume. It did, on 2026-10-22: it flashes
  the SPI EEPROM in place rather than staging a `recovery.bin`, so there is no checkpoint and
  no undo. → `docs/pi-history/bootloader-eeprom.md`, #308.
- **Debian LTS's architecture and package coverage for trixie.** D6 uses the dates; the
  limits are flagged there as the condition that reopens it.

## Decision

### D1 — A `platform-updates` check tells the operator, and the bus already has what it needs

**Verdict: build it. It is the one item here with no manual alternative, because the
manual alternative measured 209 days.**

The gap #298 names is not that updates are missing. It is that **the state of this host's
updates is only ever known when somebody is told to go and look**, which is how this ADR
exists. Every figure in *Context* came from a session, by hand, on request.

A new component, in the shape the platform already uses: a `platform-updates` console
script with `run` and `check-config` subcommands, a `Type=oneshot` unit and a timer, a line
in `home_platform.registry.UNITS`, and `install.sh` shipping both. `pi-sleep` is the
precedent down to the unit file.

It publishes **two** things, and the split is the answer to "without a daily notification
that gets ignored":

- a **retained** `SystemStatus` on `home/system/updates/status`, every run. Retained means
  the UI and anything else can read the current answer without waiting for the next run,
  which is what makes a daily cadence enough. This is what `SERVICE_STATUS` in
  `home_platform.bus.contracts` is already for.
- a `Notification` on `home/notify/updates/telegram`, **only when something is due**. Nothing due,
  nothing sent. `platform-notifier` already delivers that topic and `BusNotifier` already
  publishes to it, so no new bus contract is needed — which keeps the `bus/contracts.py`
  rule satisfied by not touching it.

What counts as due, and the severity it carries:

| Condition | Severity |
|---|---|
| any package from `Debian-Security` pending — the timer should have taken it and did not | `critical` |
| the last attended upgrade is older than 35 days | `warning` |
| a reboot is required, or the running kernel is not the installed one | `warning` |
| the EEPROM's `LATEST` is newer than its `CURRENT` | `warning` |
| anything else pending | carried in the retained status, and sent in no message of its own |

The 35 days is one calendar month plus slack, so a monthly routine that slips a few days
does not generate a message for having slipped.

**It reads, and it never installs.** The readings are the ones this ADR took and they need
no root: `apt-get -s upgrade` for the totals, `apt list --upgradable` for the origins,
`unattended-upgrade --dry-run` for what the policy would take, the mtime of
`/var/lib/systemd/timers/stamp-apt-daily-upgrade.timer` for when the timer last ran,
`/var/log/apt/history.log` for when a person last upgraded, and `rpi-eeprom-update` for the
firmware pair. A check that could install would be a second thing that changes this host
outside the deploy path, and ADR 0004 D2 exists to stop that.

**It goes behind a `Capability`, and it raises rather than guessing.** `apt`, `dpkg` and
`rpi-eeprom-update` exist on the Pi and not on the laptops, which is architecture rule 8
exactly. `Capability` gains a third member beside `PI_HARDWARE` and `SYSTEMD`, and
`require` raises on a development profile — a check that returned "0 pending" on a laptop
would be a plausible default, which rule 8 forbids by name.

**It is a service, not a capability on its own.** Rule 7 wants a new kind of thing to be
additive, and this is a peer of `pi-sleep`: it imports nothing from the agent and the agent
imports nothing from it.

**What would reopen it:** a notification that gets ignored anyway. The retained status is
the part that must work; if the Telegram line turns into noise, the cadence or the
thresholds move, not the check.

### D2 — The unattended policy takes `trixie-updates` as well, and stops at Debian's edge

**Verdict: widen by one suite. Reject the Raspberry Pi archive, and reject Tailscale.**

`52home-monitoring` grows one line:

```
"origin=Debian,codename=${distro_codename}-updates,label=Debian";
```

`trixie-updates` is `a=stable-updates, o=Debian, l=Debian` — Debian's own channel for
fixes too urgent to wait for a point release. It is small, it is curated by the same people
as `trixie-security`, and on **this** host it cannot touch the kernel or the firmware,
because neither comes from Debian: `linux-image-rpi-2712` is `+rpt` and
`/boot/firmware` is Raspberry Pi's. So the widening that D2 left undecided has a half with
a genuinely small blast radius, and it is this one.

**The Raspberry Pi archive stays attended, and the three readings are why.** There is no
security suite to select (reading one), so automating it is all-or-nothing; the
all-or-nothing includes the one package family that has already taken a headless Wi-Fi-only
Pi off the network this quarter, three days before its fix existed (reading two); and the
fallback when it goes wrong is standing in front of the board. D2's reopening condition
asked whether the desktop coming off shrinks the blast radius enough. It shrinks the
*desktop* part — the 18 pending packages are all desktop leftovers and none of them matter
— but it does not shrink the kernel, the firmware or `wpasupplicant`, which is where the
measured breakage is. The answer is therefore **no**, and reading three is why that answer
does not get to be "so stay manual": the remembering moves to D1, not to the operator.

**Tailscale is rejected for a different reason.** `o=Tailscale` is a third-party origin on
this host, and `tailscaled` is the only way in when the Pi is off the home network
(ADR 0004 D9). An unattended upgrade of the remote-access path is a remote-access outage
with nobody watching. It goes in the attended routine with everything else.

`mosquitto` stays blacklisted. It is Debian's package, so widening by one Debian suite
would otherwise newly expose it, and D2 condition 2's reason — `conf.d` holding
`allow_anonymous false` and the `password_file` — is untouched by anything here.

**What would reopen the Raspberry Pi archive:** the archive publishing a security-labelled
suite, which is the thing whose absence decides this. Failing that, a year of D1's monthly
reminders being acted on would show the attended path working, and a year of them being
ignored would show it not working — and *that* is the argument that would be worth
re-weighing, with a measurement instead of a forecast.

### D3 — Kernel, firmware and reboots stay attended, monthly, and the EEPROM is a hand step

**Verdict: accept D2 condition 3 unchanged. Add a cadence, and one correction about the
firmware.**

ADR 0012 D2 condition 3 forbids an automatic reboot and the reason holds: ADR 0008 owns
when this host powers down. Nothing here changes that. What was missing is *when the
attended one happens*, and the answer is **monthly, triggered by D1's message rather than
by a date**. A fixed day on a calendar is a thing to forget; a `warning` at 35 days is not.

Three properties of this host set the shape:

- **`apt upgrade` installs new packages, so a kernel can arrive without being asked for.**
  That is how `6.18.50` landed on 2026-10-10 while `apt-get -s upgrade` had predicted it
  would be held back. The routine therefore reads `apt-get -s full-upgrade` as well, and
  treats a kernel in the plan as the signal that a reboot belongs in the same sitting.
- **The reboot is the operator's, near the board, and it is not the sleep schedule's.**
  `pi-sleep` halts and the RTC wakes; a wake is not a supervised first boot of a new
  kernel. The 2026-10-10 reboot was deliberately attended for this reason and that was
  right.
- **The EEPROM will not update itself, whatever its service says.**
  `rpi-eeprom-update.service` compares against a minimum and skips, then reports
  `BOOTLOADER: up to date` at `CURRENT Dec 8 2025` against `LATEST Sep 25 2026`. So
  `sudo rpi-eeprom-update -a` plus a reboot is a hand step that has to be in the routine,
  and D1 reports the pair so it cannot sit unnoticed for another nine months. `RELEASE` is
  `default` and stays `default`: `latest` is the feature branch, and this host has no want
  that a newer bootloader serves.

**Nothing automates `full-upgrade`.** It plans to remove `libcamera0.6` and bring in 28 new
packages, and a removal is not something to take unattended on a host whose camera stack is
half-dismantled.

**What would reopen it:** a kernel regression that reaches this board. The class is real
(raspberrypi/linux#7371, #7568) and none of the instances is a 2712; the first one that is
turns "hold the kernel back and pin it" from a rollback step in D5 into a standing policy.

### D4 — The attended routine is a skill, not a section of prose

**Verdict: a skill, with `docs/MANUAL_STEPS.md` keeping the record of each run.**

`AGENTS.md`, *Where a new rule goes*, is explicit: a multi-step procedure is a skill. The
routine is a procedure — read first, upgrade, verify, record — and it has the property that
makes a skill worth it: it is read by whoever is doing it, after a reminder, having last
done it a month ago.

The division of labour is the one the repository already uses. The **skill** carries the
steps, in order, with the reasons; `docs/MANUAL_STEPS.md` carries **what the last run
did**, with its commands and their output, because that is what keeps the host derivable
from the tip of `production` plus that file. The #281 record is the shape to follow — it
has the read-first table, the surprise, and the verification.

Four things the skill must carry that nothing else would preserve:

1. **Read first**: `apt-cache policy mosquitto`, `apt-get -s upgrade` **and**
   `apt-get -s full-upgrade` — the second because the first lied on 2026-10-10 — plus
   `apt list --upgradable` for the origins, and `rpi-eeprom-update`.
2. **`apt upgrade` is not `apt-get upgrade`.** `apt` installs new packages; the simulation
   that predicts what `apt` will do is `apt-get -s full-upgrade`, and the mismatch between
   the two is the single most expensive surprise on record here.
3. **Be near the board, and say why**: `wpasupplicant` is in the archive this routine
   takes, on a Wi-Fi-only host whose fallback is the console. That is reading two, and the
   routine is where it stops being a story and becomes a precondition.
4. **How a conffile prompt is answered**: keep the installed file, record that it was
   kept, and never let `dpkg` take a default on `/etc/mosquitto`, `/etc/ssh` or
   `/etc/NetworkManager`. The 2026-10-10 run had no prompt and that was luck, not design.

**What would reopen it:** the routine being run by something other than a person. A script
in this repository satisfies derivability better than a documented step does — ADR 0004
D2's #95 amendment says so directly — so if the attended part ever shrinks to something
`install.sh` or a unit could do, it should move there and this skill should shrink with it.

### D5 — Rollback is apt history, a pin and the kept kernels. There are no snapshots to have

**Verdict: accept the mechanisms that exist. Reject snapshots, and do not pretend to a
rollback that is not there.**

`/` is `ext4` on `/dev/mmcblk0p2` — no LVM, no btrfs, no subvolumes. A filesystem snapshot
is not available and getting one means re-imaging the host, which is a different project
with a different argument. So the honest inventory is:

| "It broke after an upgrade" | What gets us back |
|---|---|
| a package misbehaves | `/var/log/apt/history.log` names every version that moved in that run; `apt install <pkg>=<version>` puts one back, `apt-mark hold` keeps it there, and `showhold` is empty today so a hold is visible |
| the kernel misbehaves | `6.12.47` and `6.12.62` are still installed beside `6.18.50`. `apt autoremove` offers the `6.12.47` pair and is left alone for exactly this reason |
| the host does not come back at all | the physical console, and the SD card in another machine |

**Two gaps are named rather than papered over.** `history.log` rotates — `history.log.1.gz`
back to 2026-10-06 and `.3.gz` to 2025-12-22 — so the record is finite, which is fine
because a rollback happens in days not months. And the kernel rollback path is *present*
but **unexercised**: the `+rpt` packaging copies the image to `/boot/firmware/kernel_2712.img`
through a `dpkg` hook, and nobody on this host has ever rolled one back. D3's follow-up
proves it on the board rather than leaving it as an assumption in a table.

**What proves an upgrade did no harm** is the set the #281 run used, and it is the set to
keep: `check-broker` reporting `it enforces credentials, and this account is accepted`, a
password login from the laptop refused with `Permission denied (publickey)`,
`systemctl --failed` empty with `NRestarts=0` on the platform units, the UI answering over
the tailnet, and `scripts/pi_preflight.py` at 7/7. Those five cover the broker, `sshd`, the
units, the tunnel and the service account — which is every part an upgrade here has broken
or could.

**What would reopen snapshots:** moving the root filesystem, for any other reason. If `/`
is ever on something that can snapshot, the cheap rollback arrives free and this table
becomes the fallback rather than the plan.

### D6 — Trixie is good until 2028-08-09, and the release upgrade is not this ADR's problem

**Verdict: accept, with the dates written down and one limit flagged.**

Debian 13 was released on 2025-08-09. Full security support from the Debian security team
runs to **2028-08-09**; LTS then runs to **2030-06-30**. The host is on the 13.7 point
release. Raspberry Pi OS 6.0 is built on trixie and follows Debian's cycle.

What this means for the policy is the useful part: **the suite name does not change at the
LTS boundary.** `${distro_codename}-security` keeps resolving to `trixie-security`, so
`52home-monitoring` needs no edit in 2028 and the timer does not quietly stop. That is the
one thing that could have been a silent failure and is not.

Two limits, flagged because D6 is an *accept* and an accept that hides its limits is a
deferral:

- **Debian LTS covers a limited set of architectures and a limited set of packages**, and
  this ADR did not establish `arm64`'s standing or the package set for trixie. It used the
  dates only.
- **Debian LTS says nothing about the Raspberry Pi archive.** `+rpt` packages, the kernel
  and the firmware are Raspberry Pi's, on Raspberry Pi's schedule, and no Debian date
  governs them.

**What would reopen it:** 2028-02-09, six months out, is early enough to decide between
riding LTS to 2030 and taking the release upgrade — and D1's check is the thing that would
have to grow a second question for that to be noticed at all. Also reopened by either
limit above turning out to matter sooner: `arm64` falling outside trixie LTS, or the
Raspberry Pi archive moving to a new codename before Debian does.

## Consequences

- **A fourth platform service.** `platform-updates` joins the five units in
  `home-monitoring.target`, with a timer, a registry line and a `Capability`. The
  `UNITS` table grows a row and the UI's unit control gains it at `Control.WATCH` — it
  has nothing worth restarting.
- **`Capability` gains a third member**, and with it the first capability that is not
  hardware or `systemd`. `require` raising on a development profile is the behaviour, so
  `platform-updates run` on a laptop fails loudly and `check-config` is what a laptop can
  usefully run.
- **The unattended policy covers two Debian suites and no third-party archive.** The file
  on the Pi gains one line, which is a console change on a live host, so by ADR 0004 D2 it
  is a `docs/MANUAL_STEPS.md` step written before it is applied.
- **A monthly reminder exists that nobody has to remember.** The 209 days are the baseline
  it is measured against; if the figure after a year is anything like it, D1 failed and D2
  gets re-argued with the measurement in hand.
- **The EEPROM gap is now a tracked thing** rather than a line in a boot log that says the
  opposite of the truth.
- **Nothing here touches the send gate, the pipeline or the agent.** The check reads host
  state and publishes two topics that already exist.

## Alternatives considered

**Unattended upgrades across the Raspberry Pi archive.** Rejected in D2. The archive has no
security-labelled suite, so the policy cannot select fixes without also selecting the
kernel, the firmware and `wpasupplicant` — and `wpasupplicant +rpt1` took headless
Wi-Fi-only Pis off the network on 2026-09-20, three days before `+rpt2` fixed it, on a host
whose fallback is the physical console. **Reopened by** the archive publishing a security
suite, or by a year of D1's reminders demonstrating that the attended path does or does not
get acted on.

**Keeping everything attended and relying on discipline.** Rejected in D1 and D2 on the
host's own record: `apt upgrade` ran on 2026-03-15 and then not again for 209 days. This was
the policy, and the measurement is what it produced. **Reopened by** nothing — a policy
whose evidence is 209 days of silence does not get a second run without a mechanism beside
it.

**A daily Telegram message with the pending count.** Rejected in D1 as the thing #298 asked
not to build — "without a daily notification that gets ignored". The retained
`SystemStatus` carries the count continuously and the message is sent only when something
is due. **Reopened by** the retained topic turning out not to be read by anything, which
would make the message the only channel.

**A new bus topic for update state.** Rejected in D1. `SERVICE_STATUS` is already a
retained per-service status pattern and `TELEGRAM_NOTIFICATION` is already the notifier's
topic, so `home/system/updates/status` is an instance of an existing contract rather than a
new one. **Reopened by** the UI needing fields `SystemStatus` has no room for, at which
point it is a `contracts.py` change and a model, as ADR 0002 requires.

**A check that installs what it finds.** Rejected in D1. It would be a second path that
changes the host outside the deploy path, which is the property ADR 0004 D2 exists to
protect, and it would make `Automatic-Reboot "false"` meaningless by the back door.

**Automatic reboots, or letting the sleep schedule's wake serve as the reboot.** Rejected
in D3, as ADR 0012 D2 condition 3 already had. A wake from `halt` is not a supervised first
boot of a new kernel, and ADR 0008 owns when this host powers down.

**`FIRMWARE_RELEASE_STATUS="latest"`.** Rejected in D3. It is the feature branch; this host
wants the bootloader to be current on its default branch, not ahead of it. **Reopened by**
needing a bootloader feature that only `latest` carries.

**Masking `rpi-eeprom-update.service`.** Rejected in D3. It is not doing anything wrong —
it applies a minimum-version floor, which is what it is for. The fault is reading its
`BOOTLOADER: up to date` as a statement about the latest version, and the fix for a
misreading is D1 reporting the pair, not disabling a unit.

**Filesystem snapshots before each upgrade.** Rejected in D5: `/` is `ext4` on an SD card
partition, so there is nothing to snapshot with, and re-imaging the host to get one is a
different project. **Reopened by** the root filesystem moving for any other reason.

**A section of `docs/MANUAL_STEPS.md` instead of a skill for the routine.** Rejected in D4
on `AGENTS.md`'s own classification — a multi-step procedure is a skill, and that file
keeps the record of each run instead. **Reopened by** the routine shrinking to something
`install.sh` or a unit can do, which would beat both.

**Installing `powermgmt-base` so `unattended-upgrades` stops logging that it skipped the
battery check.** Rejected as noise: the host is mains-powered, the message is informational,
and a package installed to silence a log line is a package to maintain.

**Refreshing the package lists for this ADR.** Rejected as unnecessary rather than
undesirable. `sudo apt update` is not in the Pi's sudo allowlist, a non-interactive `ssh`
cannot supply a password, and no decision above turns on a count being fresher than eleven
hours. `apt-daily.timer` refreshes them anyway.
