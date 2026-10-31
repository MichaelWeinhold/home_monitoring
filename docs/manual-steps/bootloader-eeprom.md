# The bootloader EEPROM

**Decided in ADR 0013 D3, under #308, and applied on 2026-10-22 at 14:57.**

**State.** The EEPROM holds the `default` release of 2026-09-25, epoch **1790351949**, flashed by
hand after nine months behind. `rpi-eeprom-update` reads `BOOTLOADER: up to date` with `CURRENT`
equal to `LATEST`, and exits `0`. `/etc/default/rpi-eeprom-update` keeps
`FIRMWARE_RELEASE_STATUS="default"`: `latest` is the feature branch and this host has no want it
serves. `/boot/firmware` holds no `pieeprom*` and no `recovery*` — the tool cleans up after a
verified write. `rpi-eeprom-update.service` stays `enabled` and stays a **minimum-version floor
rather than a catch-up**, which ADR 0013 D3 rejects masking, so the next gap is
`platform-updates`' to report and the operator's to close.

⚠️ **`-a` flashes this board during the command; it stages nothing.** The `recovery.bin` route
is the Pi 4 / CM4 one. Here the script probes for `flashrom`, finds the SPI EEPROM on
`/dev/spidev10.0`, writes `/boot/firmware/pieeprom.upd` and flashes it in place, then verifies by
reading the chip back — so there is no checkpoint, `-r` cancels nothing, and the minute carrying
`*** Do not disconnect the power ***` is over when the command returns. The reboot is still
required: `CURRENT` comes from `/proc/device-tree/chosen/bootloader/build-timestamp`, the
**running** bootloader, so it does not move until one.

⚠️ `rpi-eeprom-update` **exits 1** both when an update is available and when it fails; only the
`CURRENT`/`LATEST` pair on stdout tells them apart. → #333.

**Reproduce**, when `platform-updates` reports the firmware reason again. The operator's at the
board: `rpi-eeprom-update -a` and `reboot` are outside the allowlist, and a bootloader that does
not come back is not reachable over SSH at all.

```bash
rpi-eeprom-update
cat /etc/default/rpi-eeprom-update
ls -l /boot/firmware/ | grep -iE "pieeprom|recovery"
df -h /boot/firmware
sudo -u platform-ui cat /var/lib/platform-ui/sleep-schedule.json
sudo rpi-eeprom-update -a
sudo reboot
```

Nothing staged, `"sleep": null` and room on `/boot/firmware` are what the reads establish — a
`halt` from `pi-sleep` part-way through the write is the one interruption it cannot survive
(ADR 0008 D4). `sudo -u platform-ui cat` is not in the allowlist, so it prompts: fine at the board,
and it fails over SSH. → ADR 0018 D3.

**Verify.** `rpi-eeprom-update` reads `CURRENT` at the release above, then the set in
`.claude/skills/upgrading-the-pi/SKILL.md`, *Verify*. If `CURRENT` has not moved, record what the
tool says about why and **stop** — never repeat it.

**Undo.** None from the host: the old image is not kept, and
`/var/lib/raspberrypi/bootloader/backup` holds the bootloader *config*. The documented route is a
rescue image written with Raspberry Pi Imager to the SD card this host also boots from, and it
has **never been exercised here** — documented, not tested.

→ `docs/pi-history/bootloader-eeprom.md` for the record.
