---
name: upgrading-the-pi
description: The monthly attended upgrade on the Raspberry Pi — what to read before it, why `apt upgrade` is not `apt-get upgrade`, how a conffile prompt is answered, the EEPROM hand step, what a rollback here actually consists of, and the verification set that ends it. Use when platform-updates has reported something due, or before any deliberate apt upgrade on the Pi.
---

# The monthly attended upgrade

Decided in `docs/adr/0013-keeping-the-pi-up-to-date.md`, D3 to D5. The timer takes Debian's
security and `-updates` suites by itself; **everything else moves only here** — the Raspberry
Pi archive, the kernel, the firmware, Tailscale, and anything `full-upgrade` would remove.

This file holds the steps. **`docs/MANUAL_STEPS.md`, *Security updates*, holds the state each
run leaves**, and `docs/pi-history/security-updates.md` holds what the run printed. Both, every
time: a run that is not written down leaves the host underivable from the tip of `production`
plus that file, which is the property ADR 0004 D2 exists to protect. → ADR 0016 D2.

## When it runs, and who runs it

**Monthly, triggered by the message and not by a date.** `platform-updates` sends a `warning`
at 35 days — one calendar month plus slack — and that message is the trigger. A fixed day on a
calendar is a thing to forget. → ADR 0013 D1.

**The operator runs every command in their own terminal, standing near the board.** Three
reasons, and none of them is optional:

- `sudo apt` is not in the Pi's sudoers allowlist, and a non-interactive `ssh` has no terminal
  to type a password into. A session cannot take this routine even if it wanted to.
- `wpasupplicant` is in the archive this routine takes, on a **Wi-Fi-only** host whose only
  fallback is the physical console. `+rpt1` took headless Wi-Fi-only Pis off the network on
  2026-09-20, three days before `+rpt2` fixed it (RPi-Distro/repo#411).
- `apt` is in ADR 0004 D2's **Ask** set, so each command is asked for by name and its record is
  written in the same change.

**Check the sleep window before starting.** `pi-sleep` halts this host on a schedule, and a
`halt` part-way through `dpkg` is the one failure this routine can cause by itself. Read
`sleep-schedule.json` — `"sleep": null` is what "nothing will halt the board" looks like.
→ ADR 0008 D4.

## 1. Read first, and keep the readings

```bash
apt-cache policy mosquitto
apt-get -s upgrade
apt-get -s full-upgrade
apt list --upgradable
rpi-eeprom-update
```

Each answers a different question, and the set is not shortenable:

| Reading | What it decides |
|---|---|
| `apt-cache policy mosquitto` | whether the broker moves. It is blacklisted for the timer, not for this routine |
| `apt-get -s upgrade` | the conservative plan — what moves with nothing new installed |
| `apt-get -s full-upgrade` | **what `apt upgrade` will actually do**, including new packages and removals |
| `apt list --upgradable` | the origins: `+rpt` is Raspberry Pi's archive, `stable-security` is Debian's, `o=Tailscale` is neither |
| `rpi-eeprom-update` | the `CURRENT` and `LATEST` pair. Read the dates, never the prose — see step 5 |

Write the counts down before anything moves. `/var/log/apt/history.log` will name what moved
afterwards, but only this reading says what was *expected* to.

## 2. `apt upgrade` is not `apt-get upgrade`

**`apt upgrade` installs new packages. `apt-get upgrade` does not.** So the simulation that
predicts what `apt upgrade` will do is `apt-get -s full-upgrade`, and the gap between the two
is the most expensive surprise on record here: on 2026-10-10 `apt-get -s upgrade` reported the
kernel held back, and `apt upgrade` installed `linux-image-6.18.50+rpt-rpi-2712` anyway. It
became the next boot's kernel the moment `dpkg` copied it to `/boot/firmware/kernel_2712.img`.

Two consequences for this step:

- **A kernel in the plan means a reboot in the same sitting.** Not left for the next wake:
  a wake from sleep is not a supervised first boot of a new kernel.
- **A removal in the plan is a stop.** `full-upgrade` has planned to remove `libcamera0.6`
  before now. Read what would go, and if it is not something to lose, take the named packages
  with `sudo apt install <names>` instead of taking the whole plan. → ADR 0013 D3.

## 3. Take it

```bash
sudo apt update
sudo apt upgrade
```

Watch it rather than leaving it. If step 2 said a removal was planned and that was not wanted,
this is `sudo apt install <names>` instead — `apt install` takes exactly what it is given.

## 4. A conffile prompt is answered by keeping the installed file

`dpkg` asks when a package ships a changed config file that has also been edited on this host.
**Keep the installed one** — that is `N`, the default, and it is also what this repository's
whole deployment story assumes: every `/etc` file this platform depends on was written by a
step in `docs/MANUAL_STEPS.md`.

**Never let `dpkg` take the maintainer's version** on `/etc/mosquitto`, `/etc/ssh` or
`/etc/NetworkManager`. Those three hold `allow_anonymous false` and the broker's password
file, the key-only sshd drop-in, and the Wi-Fi connection that is this host's only link.

**Record every prompt that appeared and how it was answered**, in the run's record. The
2026-10-10 run had no prompt at all, and that was luck rather than design — so the absence of
a prompt is also worth writing down.

## 5. The EEPROM, when `platform-updates` says it is behind

`rpi-eeprom-update.service` compares the bootloader against a **minimum version** and skips,
then prints `BOOTLOADER: up to date` while nine months behind. It will never close that gap.
So when the check reports the firmware reason:

```bash
sudo rpi-eeprom-update -a
sudo reboot
```

Then `rpi-eeprom-update` again, and the new `CURRENT` goes in the record. **`RELEASE` stays
`default`** — `latest` is the feature branch, and this host has no want that a newer
bootloader serves. → ADR 0013 D3.

**`-a` flashes this board during the command — it stages nothing.** The script finds the
SPI EEPROM on `/dev/spidev10.0`, writes `/boot/firmware/pieeprom.upd` and flashes it in
place, so there is no checkpoint to stop at and `-r` cancels nothing. The `recovery.bin`
route is the Pi 4 / CM4 one. **Reboot anyway**: `CURRENT` reads the running bootloader and
moves at no other time. → #308. `docs/MANUAL_STEPS.md`, *The bootloader EEPROM*, has the
step in full and says whether a catch-up is still owed.

## 6. The reboot

It belongs in this sitting whenever the kernel or the firmware moved, and it is the operator's,
at the board. `systemd-analyze`, `systemctl is-system-running` and `journalctl -b -p err` are
read on the way back up — the last one for lines that are *not* from a platform unit as much
as for lines that are.

## 7. Verify, with the set that covers every part an upgrade here has broken

| Check | What it must say |
|---|---|
| `check-broker` | `it enforces credentials, and this account is accepted`, exit 0 |
| a password login from the laptop | `Permission denied (publickey)`, exit 255 — the sshd drop-in survived |
| `systemctl --failed`, and `NRestarts=` per platform unit | empty, and `0` |
| the UI over the tailnet | HTTP 200 |
| `scripts/pi_preflight.py` | **7/7** |

Those five cover the broker, `sshd`, the units, the tunnel and the service account. `is-active`
is not among them on purpose: with `Restart=on-failure` a crash-looping unit reads as active
between attempts. → `using-the-raspberry-pi`, *Observe*; ADR 0013 D5.

## 8. Write the run down

In one change, in two places:

- **`docs/MANUAL_STEPS.md`, *Security updates*** — what is now true: the versions a later
  step depends on, every conffile kept, any hold, and each surprise as one ⚠️ line beside the
  command it constrains.
- **`docs/pi-history/security-updates.md`** — the run, in the shape the #281 record uses: the
  read-first table, what actually moved, every conffile prompt, and the verification table
  with real values in it. `platform-updates` reads
`/var/log/apt/history.log` for the attended date, so a run that happened is a run the check
stops warning about — which is the other reason the record is not paperwork.

## Rolling back

There are **no filesystem snapshots** to take. `/` is `ext4` on `/dev/mmcblk0p2` — no LVM, no
btrfs, no subvolumes — so a snapshot is not available and getting one means re-imaging the
host. What exists instead:

| "It broke after an upgrade" | What gets us back |
|---|---|
| a package misbehaves | `/var/log/apt/history.log` names every version that moved in that run. `sudo apt install <pkg>=<version>` puts one back and `sudo apt-mark hold <pkg>` keeps it there. Read `apt-mark showhold` first, so the hold you add is the only one you did not expect |
| the kernel misbehaves | older kernels stay installed beside the running one — `dpkg -l 'linux-image-*'` lists them, and the last run's record in `docs/MANUAL_STEPS.md`, *Security updates*, says which were kept. `apt autoremove` offers to remove them and is **left alone** for exactly this reason |
| the bootloader misbehaves | **nothing on the host.** `-a` flashes in place and keeps no copy of the old image, and `/var/lib/raspberrypi/bootloader/backup` holds the bootloader *config*, not the image. The route is a rescue image written with Raspberry Pi Imager to an SD card, and it has never been exercised here — measured under #308 |
| the host does not come back at all | the physical console, and the SD card in another machine |

⚠️ **The kernel rollback path is present and has never been exercised.** The `+rpt` packaging
copies the image to `/boot/firmware/kernel_2712.img` through a `dpkg` hook, and nobody on this
host has ever rolled one back — so reinstalling an older `linux-image` *should* put that file
back, and this line is the only honest thing to say about it until someone proves it at the
board. Treat it as untested, not as a plan: if the kernel is the suspect and the host still
boots, pinning the working kernel with `apt-mark hold` is the move that is known to work.

`history.log` rotates, so the record is finite — `.1.gz` and `.3.gz` go back months, not
years. That is fine for a rollback, which happens in days.

## What this is not

- **Not the unattended path.** Debian's `-security` and `-updates` suites are taken by
  `apt-daily-upgrade.timer` under `/etc/apt/apt.conf.d/52home-monitoring`, and that file is
  changed only as *Security updates* describes. → ADR 0013 D2.
- **Not `platform-updates`.** The check reads and never installs; it is what tells you this
  routine is due. → ADR 0013 D1.
- **Not a release upgrade.** Trixie has security support to 2028-08-09, and moving to the next
  Debian is its own decision. → ADR 0013 D6.
- **Not a deployment.** Promoting this repository to the Pi is
  `.claude/skills/promoting-to-production/SKILL.md`, and the two are kept apart so a failed
  upgrade is never diagnosed as a failed deploy.
