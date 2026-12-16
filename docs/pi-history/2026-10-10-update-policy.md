# The 2026-10-10 update-policy readings

Moved verbatim from `docs/MANUAL_STEPS.md`, a section of its own, under #348. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## The 2026-10-10 update-policy readings

Taken under #298 between 11:47 and 11:53 CEST, from one laptop on the home network, with
`scripts/pi_preflight.py` **7/7** immediately beforehand. **Nothing was changed.** The
decisions these readings carry are `docs/adr/0013-keeping-the-pi-up-to-date.md`; what is
here is the record, so a later session can re-run a command rather than believe this file.

- [x] **One Ask, run on an explicit yes.** `apt` and the file reads are in ADR 0004 D2's
      Ask set; every form below is read-only, installs nothing and prints no secret. Asked
      and answered on 2026-10-10, and recorded here because D2's second condition is the
      record and not the permission. The package lists were the ones `sudo apt update` left
      at 00:12, **eleven hours old** — `sudo apt update` is not in the sudoers allowlist
      and a non-interactive `ssh` has no terminal for the password, so this session could
      not refresh them.

      ```bash
      ssh rp5 'apt list --upgradable'
      ssh rp5 'apt-get -s upgrade'
      ssh rp5 'apt-get -s full-upgrade'
      ssh rp5 'apt-cache policy'
      ssh rp5 'apt-cache policy mosquitto'
      ssh rp5 'apt-mark showhold'
      ssh rp5 'cat /etc/apt/sources.list.d/raspi.sources'
      ssh rp5 'cat /etc/apt/apt.conf.d/52home-monitoring'
      ssh rp5 'cat /etc/default/rpi-eeprom-update'
      ssh rp5 'cat /var/log/unattended-upgrades/unattended-upgrades.log'
      ssh rp5 'zcat -f /var/log/apt/history.log*'
      ssh rp5 'ls -l /var/lib/systemd/timers/*apt*'
      ```

- [x] **Pending**, as the lists stood:

      | Reading | Value |
      |---|---|
      | `apt list --upgradable` | **18**, of which **0** security and 12 `+rpt` — all `libcamera`, `pipewire` and `rpicam-apps` |
      | `apt-get -s upgrade` | `0 upgraded, 0 newly installed, 0 to remove and 18 not upgraded` |
      | `apt-get -s full-upgrade` | takes all 18, brings in `awb-nn` and others, removes `libcamera0.6` |
      | `apt-mark showhold` | empty |
      | `mosquitto` | `2.0.21-1` from `deb.debian.org trixie/main`, candidate the same, so it does not move |

- [x] **The archives, which is the reading ADR 0013 D2 turns on.** The Raspberry Pi archive
      publishes **one** suite, with no security label and no security codename:

      ```
      500 http://archive.raspberrypi.com/debian trixie/main arm64 Packages
          release o=Raspberry Pi Foundation,a=stable,n=trixie,l=Raspberry Pi Foundation,c=main
      ```

      Debian publishes three — `trixie` (`v=13.7`, `l=Debian`), `trixie-updates`
      (`a=stable-updates`, `l=Debian`) and `trixie-security` (`a=stable-security`,
      `l=Debian-Security`) — and `trixie-backports` and `pkgs.tailscale.com`
      (`o=Tailscale`) are configured as well. **So `security only` cannot be expressed
      against the Raspberry Pi archive at all.** → ADR 0013 D2.

- [x] **The policy and the timer.** `52home-monitoring` is as #281 wrote it. Two
      `unattended-upgrades` runs have ever happened — 00:26:12 and 11:51:27 on 2026-10-10,
      both `No packages found that can be upgraded unattended`.
      `apt-daily-upgrade.timer`: `LAST Sat 2026-10-10 11:51:25`,
      `NEXT Sun 2026-10-11 06:13:56`.

- [x] **The attended cadence, from `/var/log/apt/history.log*`** — every `apt` invocation
      since 2025-12-12. `apt upgrade` ran on **2026-03-15 10:59** and then not again until
      **2026-10-10 00:12**: **209 days**. The only other upgrade of any kind is
      `packagekit role='update-packages'` on 2025-12-12 17:50. → ADR 0013 D1, the
      measurement the whole decision rests on.

- [x] **Firmware.** `rpi-eeprom` is `28.33-1` and the EEPROM is not:

      ```
      Skipping automatic bootloader upgrade. current 1765222194 >= min 1746713597
      BOOTLOADER: up to date
         CURRENT: Mon Dec  8 07:29:54 PM UTC 2025 (1765222194)
          LATEST: Fri Sep 25 03:59:09 PM UTC 2026 (1790351949)
         RELEASE: default
      ```

      ⚠️ **`rpi-eeprom-update.service` is a minimum-version floor, not a catch-up.** It is
      `enabled` and it did run at 00:53 on 2026-10-10, after the reboot onto 6.18.50. It
      compares against `min`, skips, and then prints `BOOTLOADER: up to date` while the
      EEPROM is nine months behind its own `default` branch. Nothing on this host will
      close that gap on its own. → ADR 0013 D3.

- [x] **Rollback surface.** `/` is `ext4` on `/dev/mmcblk0p2`, 43G free of 58G;
      `/boot/firmware` 432M free of 510M. No LVM and no btrfs, so **there is no snapshot to
      take**. Three kernels are installed — `6.12.47`, `6.12.62` and `6.18.50`, all
      `+rpt1` — with `linux-image-rpi-2712` pointing at `6.18.50` and `uname -r` reading
      `6.18.50+rpt-rpi-2712`. → ADR 0013 D5.

- [x] **A window was missed, and nothing said so.** The operator powered the Pi off by hand
      this morning, so the 06:26 `apt-daily-upgrade` run did not happen; systemd's
      `Persistent` catch-up fired it at **11:51:25**, eighteen minutes after the host came
      back. Nothing was pending, so nothing was lost — but no reading anywhere says the
      window was missed, which is ADR 0013 D1's argument in one observation.

      ⚠️ `uptime -s` read `2026-10-10 11:33:32` while every platform unit and
      `multi-user.target` reported starting at **00:53**, inside a single boot ID whose
      journal has a ten-hour gap. **Unresolved, and nothing rests on it** — the operator's
      account is the fact used.
