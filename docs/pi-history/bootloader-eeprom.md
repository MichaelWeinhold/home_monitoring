# The bootloader EEPROM — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *The bootloader EEPROM*, under #349. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## The bootloader EEPROM

**Decided in ADR 0013 D3, under #308.** As it was read, the EEPROM on this board was nine
months behind its own release branch, and the service that looks like it would fix that said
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

**How the tool does it**, from its own `-h` on this host, read on 2026-10-11 — and the first
bullet turned out **not to describe this board**, which the run of 2026-10-22 below measured:

- `-a` writes `recovery.bin`, `pieeprom.upd` and `pieeprom.sig` to the boot partition. **It
  does not flash anything.** At the next boot the ROM runs `recovery.bin`, which updates the
  EEPROM, renames itself to `recovery.000` so it cannot run twice, and resets the system.
  ⚠️ **Wrong here.** That is the Pi 4 / CM4 route. This Pi 5 has `flashrom` and an SPI
  EEPROM, so `-a` flashes it during the command. → *The catch-up applied* below.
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

⚠️ **If the board does not come back, the recovery path has never been exercised here.**
Raspberry Pi's documented route is a bootloader rescue image written to an SD card, which the
ROM loads instead of the installed bootloader; this host boots from `/dev/mmcblk0`, so the card
is also where the rest of it lives. Nobody on this host has tried it, which is why the step
stops at the first refusal rather than retrying. Still true after the run below: it came back,
so the route is still only documented.

## The catch-up applied, 2026-10-22 — #308

Nine months and twelve days after the release, and twelve days after it was first read here.

### Read first — nothing staged, nothing pending

```
$ rpi-eeprom-update
*** UPDATE AVAILABLE ***
BOOTLOADER: update available
   CURRENT: Mon Dec  8 07:29:54 PM UTC 2025 (1765222194)
    LATEST: Fri Sep 25 03:59:09 PM UTC 2026 (1790351949)
   RELEASE: default (/usr/lib/firmware/raspberrypi/bootloader-2712/default)

$ cat /etc/default/rpi-eeprom-update
FIRMWARE_RELEASE_STATUS="default"

$ ls -l /boot/firmware/ | grep -iE "pieeprom|recovery"
(no output)

$ df -h /boot/firmware
/dev/mmcblk0p1  510M   79M  432M  16% /boot/firmware

$ sudo -u briefing cat /var/lib/briefing-agent/sleep-schedule.json
[sudo] password for michi:
{
  "sleep": null
}
```

The pair is unchanged from 2026-10-10, so nothing closed the gap on its own in twelve days —
which is the whole of D3's argument, now visible rather than asserted. Nothing was staged, so no
earlier attempt was half-applied. `"sleep": null`, so no `halt` from `pi-sleep` could land in
the middle of the write. `sudo -u briefing cat` is not in the allowlist and prompted for a
password; at the board that is merely noise, over SSH it would have failed outright.

⚠️ The hand run says `update available` where `rpi-eeprom-update.service` said `BOOTLOADER: up
to date` the same morning. Both are the same tool on the same board: the unit passes `-s` and
asks whether a **floor** is met, a hand run asks whether a newer release exists.

### `-a` flashed it, during the command

```
$ sudo rpi-eeprom-update -a
*** PREPARING EEPROM UPDATES ***
BOOTLOADER: update available
   CURRENT: Mon Dec  8 07:29:54 PM UTC 2025 (1765222194)
    LATEST: Fri Sep 25 03:59:09 PM UTC 2026 (1790351949)
   RELEASE: default (/usr/lib/firmware/raspberrypi/bootloader-2712/default)
Checking flashrom probe
Detected flash chip: Winbond W25Q16.V, capacity 2048 kB
   CURRENT: Mon Dec  8 07:29:54 PM UTC 2025 (1765222194)
    UPDATE: Fri Sep 25 03:59:09 PM UTC 2026 (1790351949)
    BOOTFS: /boot/firmware
'/tmp/tmp.LpCH2EZxso' -> '/boot/firmware/pieeprom.upd'

UPDATING bootloader. This could take up to a minute. Please wait

*** Do not disconnect the power until the update is complete ***

If a problem occurs then the Raspberry Pi Imager may be used to create
a bootloader rescue SD card image which restores the default bootloader image.

flashrom -p linux_spi:dev=/dev/spidev10.0,spispeed=16000 -w /boot/firmware/pieeprom.upd
Verifying update
VERIFY: SUCCESS
UPDATE SUCCESSFUL
```

⚠️ **The documented mechanism was wrong for this board, and that is this run's main finding.**
The step promised a staging checkpoint — `recovery.bin` on the boot partition, the ROM applying
it at the next boot, `-r` to change your mind — and told the operator that stopping there cost
nothing. On this Pi 5 the script probes for `flashrom`, finds the SPI EEPROM on
`/dev/spidev10.0`, writes `pieeprom.upd` and flashes it **in place**, then verifies by reading
the chip back. So there was no checkpoint, `-r` would have cancelled nothing, and the
irreversible minute had already passed when the command returned. `VERIFY: SUCCESS` is flashrom
reading the chip, so the new image was on the EEPROM before any reboot. The `recovery.bin`
route the help text describes is the Pi 4 / CM4 one.

⚠️ It was run **over SSH, not at the board**, so the HDMI monitor the step calls for was not
watching. The flash succeeded and the board came back, which makes this a risk that passed
rather than a cost paid — the step keeps asking for the monitor, because what it guards against
is the boot that does not come back.

The `ls` that followed matched nothing: no `pieeprom*`, no `recovery*`. The tool removes
`pieeprom.upd` once flashrom has verified it, so on this board an empty `/boot/firmware` listing
after the fact is success and not a missing write.

### The reboot, and the first boot on the new bootloader

```
$ sudo reboot
Connection to rasperypi5.local closed by remote host.
```

Back at 15:00:12, SSH answering at 15:00:28.

```
$ rpi-eeprom-update          # exit 0
BOOTLOADER: up to date
   CURRENT: Fri Sep 25 03:59:09 PM UTC 2026 (1790351949)
    LATEST: Fri Sep 25 03:59:09 PM UTC 2026 (1790351949)
   RELEASE: default (/usr/lib/firmware/raspberrypi/bootloader-2712/default)

$ vcgencmd bootloader_version
2026/09/25 15:59:09
version 1accd6659983613cd104973ce2432da14f1a7682 (release)
timestamp 1790351949
update-time 1792673820
capabilities 0x0000007f

$ uname -r
6.18.50+rpt-rpi-2712

$ systemd-analyze
Startup finished in 1.787s (kernel) + 14.420s (userspace) = 16.208s
```

`CURRENT` now equals `LATEST`, and the tool exits `0` — which is also the first time its exit
status and its prose agree here. `update-time 1792673820` is 2026-10-22 12:57:00 UTC, the flash
itself; `timestamp 1790351949` is the image. The kernel did **not** move: `6.18.50+rpt-rpi-2712`
is what it was, because an EEPROM write is not a kernel upgrade.

⚠️ Before the reboot, `rpi-eeprom-update` still read `CURRENT: 1765222194`. That is correct and
not a refusal: the default read path is `/proc/device-tree/chosen/bootloader/build-timestamp`,
the bootloader that is **running**, not the image on the chip.

**Boot time did not change.** The previous boot, read out of the shutdown archive
`journal-archive.service` wrote at the reboot, finished in `1.709s (kernel) + 14.602s
(userspace) = 16.312s`; this one in `16.208s`. A boot three archives back was `19.651s`, so the
spread between ordinary boots here is larger than anything the new bootloader did. The archive
also records that ADR 0011 D6 caught this reboot like the others.

### The verification set

| Check | Reading |
|---|---|
| `systemctl is-system-running` | `running` |
| `systemctl --failed` | empty |
| `briefing-agent.service` | `active/running`, `NRestarts=0`, since 15:00:22 |
| `platform-ui.service` | `active/running`, `NRestarts=0`, since 15:00:22 |
| `platform-notifier.service` | `active/running`, **`NRestarts=1`**, since 15:00:34 |
| `journal-archive.service` | `enabled`, `active/exited`, `NRestarts=0` |
| `pi-sleep.timer`, `platform-updates.timer` | `enabled`, `active/waiting` |
| `check-broker` | `as platform accepted`, `anonymous refused — [code:135] Not authorized`, `it enforces credentials, and this account is accepted`, exit 0 |
| the UI | `http=200` on `127.0.0.1:8080`; `ss -tln` shows 8080 and 1883 on loopback only |
| `scripts/pi_preflight.py` | **7/7** at the `production` revision |

The notifier's one restart is the reachability pattern this host has had before, and the journal
says so outright: `bus connected` at 15:00:24, then `telegram did not answer, so the notifier is
not ready` with `ConnectError` 117 ms later, exit `1`, a scheduled restart at 15:00:34, and
`notifier ready` on the second start. Telegram was not resolvable two seconds after boot.
`Restart=on-failure` is what covered it, and the EEPROM has nothing to do with it.

⚠️ **The preflight needs the `production` revision to read 7/7, and this is why.** Run from a
tree on `main`, check 6 fails with `holds no /srv/home_monitoring/.venv/bin/platform-sentinel`:
the preflight derives its entry points from the unit files **in the tree it runs from**, and
`platform-sentinel.service` is on `main` and not yet on `production`. The Pi is a clean
`production` checkout at `053ba97`, so it is right not to have that entry point. The run above
used `scripts/pi_preflight.py` from `origin/production` — byte-identical to the one on `main` —
against the same host. Not a fault on either side, but a laptop-ahead-of-the-Pi failure that
looks like a Pi failure, which is check 6's whole hazard.

⚠️ `systemctl start platform-updates.service` is **not** in the sudo allowlist — only
`platform-updates.timer` is — so a session cannot trigger the check on demand and the proof that
the firmware reason has gone from the daily report waits for the timer. The operator started it
by hand with their own password on 2026-10-12 for the same reason.

→ `docs/MANUAL_STEPS.md`, *The bootloader EEPROM*, for what is true on the host now.
