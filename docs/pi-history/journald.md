# journald settings for the log views — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *journald settings for the log views*, under #349. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## journald settings for the log views

Decided in `docs/adr/0001-platform-update.md` (D9) and needed by the log views of
`docs/adr/0005-platform-ui-frontend.md`. The deploy key once filed here moved to *The
Pi's GitHub credential* below under #86: the first install clones the repository, so it
is needed whether or not any of this has started.

Two of the three settings D9 names live in the unit files and arrive with a deploy:
no `StandardOutput=append:…` on either unit, and `LogRateLimitIntervalSec=0` on both.
`platform-ui.service` got them under #60 and `briefing-agent.service` under #158, and
`tests/test_install_script.py` asserts them over every unit file, so a third unit cannot
land without them. The third setting is `journald.conf`, which no deploy touches.

**Decided under #196: `journald.conf` is left alone, so there is no step here.** The journal
stays `Storage=volatile`. The vendor drop-in
`/usr/lib/systemd/journald.conf.d/40-rpi-volatile-storage.conf` sets it. There is no Log2Ram on
this Pi (`systemctl is-enabled log2ram` answers `not-found`, measured 2026-10-07 under #18), so
the earlier premise of this item was wrong. The history that a volatile journal loses at every
boot is kept by `journal-archive.service` instead. That unit arrives with a deploy and copies the
rotated journal into `/var/lib/home-platform-journal/<boot-id>/` at every orderly shutdown.
→ `docs/adr/0011-journal-archive-at-shutdown.md`.

- [x] **One reboot shows that the archive works, after the first deploy that carries it.** Two
      things in ADR 0011 are reasoned and not measured: that `journalctl --sync` and `--rotate`
      work under the unit's confinement, and that `ExecStop=` runs before journald stops. One
      reboot settles both:

      ```bash
      systemctl is-active journal-archive.service
      sudo reboot
      ls -l /var/lib/home-platform-journal
      journalctl --directory=/var/lib/home-platform-journal/<boot-id> --list-boots
      HOME_PLATFORM_PROFILE=production .venv/bin/journal-archive check-config
      ```

      The first line must say `active`, from before the reboot. After it, the directory holds
      one 32-hex boot ID for every orderly shutdown since the deploy, owned
      `root:systemd-journal` with files at `0640`. `--list-boots` names each of those boots, and
      the Logs page in the platform UI says "With N earlier boot(s) archived at shutdown" with
      the same N. `/var/log/journal` must still be empty. If the directory is
      empty instead, the archive failed, and its error went down with the boot. In that case run
      `sudo systemctl stop journal-archive.service` and then read
      `journalctl -u journal-archive.service`, which shows the same run while the journal is
      still live.

      **Done 2026-10-09, on three boots rather than one.** Four of the readings are under
      *Two operator power cycles later the same day* below. The fifth was the Logs page, and the
      owner read it in the UI: "With 3 earlier boots archived at shutdown." `check-config` under
      the production profile agreed, with `archived 3 boots, 25165824 bytes`, which is 3 × 8 MiB,
      and retention `14 boots, 256 MB`. The third directory, `ff9113e0…29e6`, is the boot that
      halted at 20:40:00 in #209's end-to-end run. So `ExecStop=` runs on a scheduled halt as
      well as on a reboot, which settles the second assumption in #196.
- [x] **Size a real day's journal.** ADR 0011 D5 keeps 14 boots and 256 MB, and both numbers
      were placeholders. Read the `bytes` that `journal-archive check-config` reports after a
      few nights, and change the constants in `home_platform.journal.archive` if they are far
      off.

      **Done 2026-10-24, and neither constant moved.** Fifteen days after the deploy that
      carried the unit, with the preflight green on all seven checks against `rp5` and a clean
      `production` checkout at `c153fc7`:

      ```
      profile     production
      archive     /var/lib/home-platform-journal
      retention   14 boots, 256 MB
      archived    13 boots, 134217728 bytes
      host        pi_hardware yes, systemd yes, packages yes
      ```

      134217728 bytes is 128 MiB exactly, and the per-boot sizes say why. `du -sb` over the
      thirteen directories reported ten of 8388608 bytes and three of 16777216, and a directory
      holds one or two files of exactly 8 MiB:

      ```
      $ ls -l /var/lib/home-platform-journal/b586e04f9ebe40e5a8420e52ec8d4d64/
      -rw-r----- 1 root systemd-journal 8388608 Oct 22 16:40 \
          system@808681547a554ba99a05943f4fda7ba9-0000000000000001-00065e6d71b3ff6e.journal
      ```

      **The archive is quantised in 8 MiB steps, not proportional to log volume.** journald
      preallocates a volatile journal file at 8 MiB, so a boot costs one of them whether it
      logged a megabyte or seven; the three 16 MiB boots are the ones that filled a file and
      opened a second. The same quantum was already visible in the 2026-10-09 reading above,
      at 3 × 8 MiB, where it read as a coincidence rather than as the unit of account.

      The copies are **not sparse**: `du -s --block-size=1` reported 134275072 against an
      apparent 134217728, so the card really carries the full 128 MiB. `df -h /` was 58G with
      43G free, 23% used, so nothing is under space pressure — the ceiling bounds growth and SD
      wear, not a shortage.

      **The count binds, not the bytes.** 14 boots is 112 MiB at one file each and 224 MiB at
      two, both under the 256 MB ceiling, which therefore engages only for a boot long enough
      to open a third file. The thirteen boots span Oct 9 to Oct 22 — thirteen in the fifteen
      days to 2026-10-24 — so 14 boots is about two weeks of history, which is what D5 was
      reaching for. → ADR 0011 D5, amended under #431.

## Moved under #548, 2026-10-27

Verbatim from `docs/MANUAL_STEPS.md`, *journald settings for the log views*, as it stood at `5b15f19`.

**Sized on 2026-10-24**: `archived 13 boots, 134217728 bytes`, which is 128 MiB exactly — ten
boots of 8 MiB and three of 16. The quantum is journald's preallocated volatile file, so a
boot costs 8 MiB whatever it logged, and 16 if it filled the first. 14 boots is therefore
112 MiB, or 224 MiB at two files each, both inside the ceiling: the **count** binds and the
256 MB is a backstop. ADR 0011 D5's constants stand, amended there rather than changed.
