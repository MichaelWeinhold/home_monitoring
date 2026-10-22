# The bootloader EEPROM — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *The bootloader EEPROM*, under #349. → ADR 0016 D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## The bootloader EEPROM

**Decided in ADR 0013 D3, under #308, and not yet applied.** The EEPROM on this board is nine
months behind its own release branch, and the service that looks like it would fix that says
the opposite. Read on 2026-10-10 at 11:48:

```
Skipping automatic bootloader upgrade. current 1765222194 >= min 1746713597
BOOTLOADER: up to date
   CURRENT: Mon Dec  8 07:29:54 PM UTC 2025 (1765222194)
    LATEST: Fri Sep 25 03:59:09 PM UTC 2026 (1790351949)
   RELEASE: default (/usr/lib/firmware/raspberrypi/bootloader-2712/default)
```

`rpi-eeprom-update.service` is `enabled`, it ran at 00:53 that morning, and it is **a
minimum-version floor rather than a catch-up**: it compares `current` against `min`, is
satisfied, skips, and prints `BOOTLOADER: up to date` anyway. The unit is not at fault — a
floor is what it is for — and ADR 0013 D3 rejects masking it for that reason. So this is a hand
step, and `platform-updates` is what keeps it from sitting unnoticed for another nine months by
reporting the `CURRENT`/`LATEST` pair every day. → `docs/pi-history/2026-10-10-update-policy.md`.

**This one is the operator's at the board, and not over SSH.** `sudo rpi-eeprom-update` and
`reboot` are both outside the allowlist, and more to the point a bootloader that does not come
back is not reachable over SSH at all. `RELEASE` stays `default`: `latest` is the feature
branch, and this host has no want that a newer bootloader serves.

**How the tool does it**, from its own `-h` on this host, read on 2026-10-11:

- `-a` writes `recovery.bin`, `pieeprom.upd` and `pieeprom.sig` to the boot partition. **It
  does not flash anything.** At the next boot the ROM runs `recovery.bin`, which updates the
  EEPROM, renames itself to `recovery.000` so it cannot run twice, and resets the system.
- The `.sig` file is a SHA256 of the image, against filesystem corruption rather than against
  an attacker — the help text says so itself.
- The current bootloader **config** is retained (`-d` is what would replace it, and is not
  used here), and a backup of it goes to `/var/lib/raspberrypi/bootloader/backup`.
- `-r` removes the staged files and cancels a pending update.

⚠️ **It reports availability through its exit status, and `1` is ambiguous.** Measured on
2026-10-11 at 22:30: with the bootloader behind, a hand run prints `BOOTLOADER: update
available` with the pair and **exits 1**, while the vendor unit — which passes `-s` — logged
`Skipping automatic bootloader upgrade. current 1765222194 >= min 1746713597` and
`BOOTLOADER: up to date` at 13:53:11 the same day. Same tool, same pair, opposite prose,
because the unit asks whether a floor is met and a hand run asks whether a newer release
exists. The script's own `die()` also exits `1`, so a non-zero status alone cannot tell "an
update is available" from "the tool failed" — only the presence of the `CURRENT`/`LATEST` pair
on stdout can. That is what #333 fixed in the reader after this exact status failed the
check's first run on the Pi.

- [ ] Read first, and keep the readings:

      ```bash
      rpi-eeprom-update
      cat /etc/default/rpi-eeprom-update
      ls -l /boot/firmware/ | grep -iE "pieeprom|recovery"
      df -h /boot/firmware
      ```

      `FIRMWARE_RELEASE_STATUS` should read `default`. Nothing should be staged yet — if
      anything is, something is already half-applied and that gets read before anything is
      added to it. `/boot/firmware` had 432M free of 510M on 2026-10-10.

      Also read the sleep window, as `briefing`, because a `halt` from `pi-sleep` part-way
      through this is the one interruption it cannot survive:

      ```bash
      sudo -u briefing cat /var/lib/briefing-agent/sleep-schedule.json
      ```

      `"sleep": null` is what "nothing will halt the board" looks like. An absent file means
      the same. → `.claude/skills/upgrading-the-pi/SKILL.md`, *When it runs*; ADR 0008 D4.

- [ ] Stage the write:

      ```bash
      sudo rpi-eeprom-update -a
      ls -l /boot/firmware/ | grep -iE "pieeprom|recovery"
      ```

      Record what it printed and which files appeared. **Nothing in the EEPROM has changed at
      this point**, so this is the last moment at which stopping costs nothing:
      `sudo rpi-eeprom-update -r` cancels it.

- [ ] Reboot, standing at the board, and watch it come back:

      ```bash
      sudo reboot
      ```

      The flash happens before the kernel starts, so a monitor on HDMI is the only thing that
      can show a failure while it is happening.

- [ ] Confirm the EEPROM moved, and record all of it:

      ```bash
      rpi-eeprom-update
      ls -l /boot/firmware/ | grep -iE "pieeprom|recovery"
      uname -r
      systemd-analyze
      ```

      `CURRENT` must read the 2026-09-25 release — epoch **1790351949**, the `LATEST` above —
      and `recovery.bin` should have become `recovery.000`. If `CURRENT` still reads
      1765222194, the write did not take: record what `rpi-eeprom-update` says about why, and
      stop rather than repeating it.

- [ ] Close with the verification set, and paste each one:

      ```bash
      systemctl is-system-running
      systemctl --failed
      systemctl show -p ActiveState,SubState,NRestarts \
          briefing-agent.service platform-ui.service platform-notifier.service
      cd /srv/home_monitoring
      HOME_PLATFORM_PROFILE=production ./.venv/bin/python -m home_platform.bus check-broker
      ```

      `running`, nothing failed, every platform unit `active running` with `NRestarts=0`, and
      `it enforces credentials, and this account is accepted`. Then the UI over the tailnet,
      and `scripts/pi_preflight.py` at **7/7** from the laptop. → ADR 0013 D5 for why these
      five and not `is-active`.

⚠️ **If the board does not come back, the recovery path has never been exercised here.**
Raspberry Pi's documented route is a bootloader recovery image written to an SD card, which the
ROM loads instead of the installed bootloader; this host boots from `/dev/mmcblk0`, so the card
is also where the rest of it lives. Nobody on this host has tried it, so treat it as the
documented route and not as a tested one — which is the reason the step before it says to stop
at the first refusal rather than retry.
