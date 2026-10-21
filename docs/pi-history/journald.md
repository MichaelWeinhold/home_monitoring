# journald settings for the log views — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *journald settings for the log views*, under #349. → ADR 0016 D2.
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
- [ ] **Size a real day's journal.** ADR 0011 D5 keeps 14 boots and 256 MB, and both numbers
      are placeholders. Read the `bytes` that `journal-archive check-config` reports after a
      few nights, and change the constants in `home_platform.journal.archive` if they are far
      off.
