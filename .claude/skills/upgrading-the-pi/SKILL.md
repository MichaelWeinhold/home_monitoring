---
name: upgrading-the-pi
description: The monthly attended upgrade on the Raspberry Pi — what to read before it, why `apt upgrade` is not `apt-get upgrade`, how a conffile prompt is answered, the EEPROM hand step, what a rollback here actually consists of, and the verification set that ends it. Use when platform-updates has reported something due, or before any deliberate apt upgrade on the Pi.
---

# The monthly attended upgrade

The timer takes Debian's security and `-updates` suites by itself; **everything else moves
only here** — the Raspberry Pi archive, the kernel, the firmware, Tailscale, and anything
`full-upgrade` would remove. → ADR 0013, D3 to D5.

**Record every run in `docs/MANUAL_STEPS.md`, *Security updates*, and in
`docs/pi-history/security-updates.md`.** → ADR 0004, D2; ADR 0016, D2.

## When it runs, and who runs it

**Run it when `platform-updates` sends its 35-day `warning`**, not on a calendar date.
→ ADR 0013, D1.

**The operator runs every command in their own terminal, near the board:**

- `sudo apt` is not in the Pi's sudoers allowlist, and a non-interactive `ssh` has no
  terminal for a password, so a session cannot take this routine.
- `wpasupplicant` is in the archive this routine takes, on a **Wi-Fi-only** host whose
  only fallback is the physical console. → RPi-Distro/repo#411.
- `apt` is in ADR 0004 D2's **Ask** set: ask for each command by name and write its record
  in the same change.

**Check the sleep window before starting** — a `pi-sleep` halt part-way through `dpkg` is
the one failure this routine can cause by itself. `"sleep": null` in
`sleep-schedule.json` means nothing will halt the board. Read it with
`sudo -u briefing cat /var/lib/briefing-agent/sleep-schedule.json`, which **asks for a
password**: the allowlist refuses that read deliberately, and this routine is already at
the keyboard that answers it. → ADR 0008, D4; ADR 0018, D3.

## 1. Read first, and keep the readings

```bash
apt-cache policy mosquitto
apt-get -s upgrade
apt-get -s full-upgrade
apt list --upgradable
rpi-eeprom-update
```

Run all five:

| Reading | What it decides |
|---|---|
| `apt-cache policy mosquitto` | whether the broker moves. It is blacklisted for the timer, not for this routine |
| `apt-get -s upgrade` | the conservative plan — what moves with nothing new installed |
| `apt-get -s full-upgrade` | the widest plan, new packages and removals. **`apt upgrade` takes its new packages, never its removals** |
| `apt list --upgradable` | the origins: `+rpt` is Raspberry Pi's archive, `stable-security` is Debian's, `o=Tailscale` is neither |
| `rpi-eeprom-update` | the `CURRENT` and `LATEST` pair. Read the dates, never the prose — see step 5 |

Write the counts down before anything moves; only this reading says what was *expected* to
move.

## 2. `apt upgrade` is not `apt-get upgrade`

**`apt upgrade` installs new packages and never removes one. `apt-get upgrade` does
neither.** So neither simulation is the prediction on its own: `apt upgrade` takes
`apt-get -s full-upgrade`'s plan **minus everything that hangs off a removal**. A kernel
that `apt-get -s upgrade` reports as held back is still installed, and becomes the next
boot's kernel once `dpkg` copies it to `/boot/firmware/kernel_2712.img`. A package held
back because taking it would remove another stays held back.

- **A kernel in the plan means a reboot in the same sitting**, never left for the next
  wake.
- **A removal in the `full-upgrade` plan is a stop, and `apt upgrade` will not make it.**
  Read what would go. Taking it is then its own decision, deliberately: `sudo apt
  full-upgrade` for the whole plan, or `sudo apt install <names>` for the part worth
  having. → ADR 0013, D3.
- **Expect the two counts to differ, and write both down.** The gap between them is the
  removal cluster, and it is what `apt upgrade` will hold back. A run where they differ
  is the normal case on this host, not a surprise to chase.
  → `docs/pi-history/security-updates.md` for what past runs measured.

## 3. Take it

```bash
sudo apt update
sudo apt upgrade
```

Watch it, against the `apt-get -s upgrade` count step 1 wrote down.

## 4. A conffile prompt is answered by keeping the installed file

**Keep the installed one** — `N`, the default. Every `/etc` file this platform depends on
was written by a step in `docs/MANUAL_STEPS.md`.

**Never let `dpkg` take the maintainer's version** on `/etc/mosquitto`, `/etc/ssh` or
`/etc/NetworkManager`. They hold `allow_anonymous false` and the broker's password file,
the key-only sshd drop-in, and the Wi-Fi connection that is this host's only link.

**Record every prompt and its answer in the run's record**, and record the absence of one.

## 5. The EEPROM, when `platform-updates` says it is behind

`rpi-eeprom-update.service` compares against a **minimum version**, prints
`BOOTLOADER: up to date` while months behind, and never closes the gap. When the check
reports the firmware reason:

```bash
sudo rpi-eeprom-update -a
sudo reboot
```

Then run `rpi-eeprom-update` again and put the new `CURRENT` in the record. **`RELEASE`
stays `default`.** → ADR 0013, D3.

**`-a` flashes this board during the command — it stages nothing**, so there is no
checkpoint to stop at and `-r` cancels nothing. **Reboot anyway**: `CURRENT` reads the
running bootloader. → #308; `docs/MANUAL_STEPS.md`, *The bootloader EEPROM*.

## 6. The reboot

Reboot in this sitting whenever the kernel or the firmware moved, with the operator at the
board. On the way back up, read `systemd-analyze`, `systemctl is-system-running` and
`journalctl -b -p err` — the last for lines from any unit, not only platform ones.

## 7. Verify

| Check | What it must say |
|---|---|
| `check-broker` | `it enforces credentials, and this account is accepted`, exit 0 |
| a password login from the laptop | `Permission denied (publickey)`, exit 255 — the sshd drop-in survived |
| `systemctl --failed`, and `NRestarts=` per platform unit | empty, and `0` |
| the UI over the tailnet | HTTP 200 |
| `scripts/pi_preflight.py` | **7/7** |

**Never substitute `is-active`**: with `Restart=on-failure` a crash-looping unit reads as
active between attempts. → `using-the-raspberry-pi`, *Observe*; ADR 0013, D5.

## 8. Write the run down

In one change, in two places:

- **`docs/MANUAL_STEPS.md`, *Security updates*** — what is now true: the versions a later
  step depends on, every conffile kept, any hold, and each surprise as one ⚠️ line beside
  the command it constrains.
- **`docs/pi-history/security-updates.md`** — the run, in the shape the #281 record uses:
  the read-first table, what moved, every conffile prompt, and the verification table with
  real values.

## Rolling back

There are **no filesystem snapshots**: `/` is `ext4` on `/dev/mmcblk0p2`.

| "It broke after an upgrade" | What gets us back |
|---|---|
| a package misbehaves | `/var/log/apt/history.log` names every version that moved in that run. `sudo apt install <pkg>=<version>` puts one back and `sudo apt-mark hold <pkg>` keeps it there. Read `apt-mark showhold` first, so the hold you add is the only one you did not expect |
| the kernel misbehaves | older kernels stay installed beside the running one — `dpkg -l 'linux-image-*'` lists them, and the last run's record in `docs/MANUAL_STEPS.md`, *Security updates*, says which were kept. **Leave `apt autoremove` alone** |
| the bootloader misbehaves | **nothing on the host.** `-a` keeps no copy of the old image, and `/var/lib/raspberrypi/bootloader/backup` holds the bootloader *config*. The route is a rescue image written with Raspberry Pi Imager to an SD card, never exercised here — #308 |
| the host does not come back at all | the physical console, and the SD card in another machine |

⚠️ **The kernel rollback path has never been exercised.** Treat reinstalling an older
`linux-image` as untested: if the kernel is the suspect and the host still boots, pin the
working kernel with `apt-mark hold`.

`history.log` rotates; `.1.gz` to `.3.gz` go back months, which covers a rollback.

## What this is not

- **Not the unattended path.** `apt-daily-upgrade.timer` takes Debian's `-security` and
  `-updates` under `/etc/apt/apt.conf.d/52home-monitoring`; change that file only as
  *Security updates* describes. → ADR 0013, D2.
- **Not `platform-updates`.** The check reads and never installs. → ADR 0013, D1.
- **Not a release upgrade.** Moving to the next Debian is its own decision.
  → ADR 0013, D6.
- **Not a deployment.** Promoting to the Pi is
  `.claude/skills/promoting-to-production/SKILL.md`; diagnose a failed upgrade and a
  failed deploy apart.
