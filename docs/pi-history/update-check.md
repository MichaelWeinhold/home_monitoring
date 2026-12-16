# The update check's first runs

Moved verbatim from `docs/MANUAL_STEPS.md`, a section of its own, under #348. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## The update check's first runs

**ADR 0013 D1, built under #302, and on the Pi since 2026-10-11.** `platform-updates` is a
`Type=oneshot` running as `briefing`, fired by `platform-updates.timer` at 06:40 with
`RandomizedDelaySec=300` and `Persistent=true`. It reads what the host still has to install and
publishes a retained `SystemStatus` on `home/system/updates/status` every run, plus a
`Notification` on `home/notify/telegram` **only when something is due**. It installs nothing.

It took **two deploys and two runs**, and both runs are kept: the first one failed, and that
failure is the evidence that this section's own acceptance line was worth having.

- [x] **Promoted and deployed at 22:21.** `production` fb8a183 → **2f49f3f**, ten commits,
      merge commit. The allowlist entries went in first — → *SSH and sudo on the Pi*, item 1 —
      and `install.sh` reported `home-monitoring.target, briefing-agent.service,
      platform-ui.service, platform-notifier.service, pi-sleep.timer, platform-updates.timer
      and journal-archive.service installed from /srv/home_monitoring and running`.
      `platform-updates check-config` ran inside that install and printed
      `host pi_hardware yes, systemd yes, packages yes`, `status home/system/updates/status,
      retained`, `alerts home/notify/telegram, only when something is due`,
      `stale after 35 days`.

      The preflight was **7/7** afterwards, with check 6 naming
      `/srv/home_monitoring/.venv/bin/platform-updates` among the entry points `briefing` can
      execute. ⚠️ **Before** that first install it read `6 FAIL … holds no
      /srv/home_monitoring/.venv/bin/platform-updates`, because the console script is what the
      install builds. A failing check 6 on the deploy that introduces a new entry point is
      expected and is not a reason to stop; a second session reading the Pi independently saw
      the same line.

- [x] **First run, 22:26:11 — it failed**, started by hand with
      `sudo systemctl start platform-updates.service`:

      ```
      {"error": "rpi-eeprom-update failed: Command '('rpi-eeprom-update',)' returned non-zero
       exit status 1.", "event": "the host could not be read", "level": "error"}
      ```

      `rpi-eeprom-update` **exits 1 when a bootloader update is available** — the very condition
      the check exists to report — and the reader treated any non-zero status as an unreadable
      host. → *The bootloader EEPROM*, the ⚠️ on exit statuses, and #333 for the fix.

      What it proved on the way down is worth as much as the fix: the failure was **loud**. A
      retained `DEGRADED` status carrying the error, an `error` log line, exit 1, and the unit
      left in `failed` — no comfortable zero invented, which is architecture rule 8 holding
      under a real fault.

- [x] **Promoted again and deployed at 22:33.** `production` 2f49f3f → **2f7af51**, carrying
      #334 (the fix) and #330 (the config page, which only came along because `production` moves
      forward from `main`). The preflight was 7/7 at 2f7af51, and the UI answered `GET /config`
      **200** and `GET /power` **303**, which is #313 live on the host.

- [x] **Second run, 22:39:56 — it worked.** `ExecMainStatus=0`, `ActiveState=inactive`,
      `systemctl --failed` empty and `is-system-running` back to `running`:

      ```
      {"reasons": ["the bootloader is behind its release"], "detail": "18 pending, 0 security,
       attended 1 days ago, bootloader 2025-12-08 of 2026-09-25", "event": "something is due",
       "level": "warning"}
      ```

      And the message arrived on the phone, which is the only place that can be checked — the
      notifier logs nothing on a successful send, so a silent success and a message that never
      arrived look identical in the journal:

      ```
      🟠 The Pi: the bootloader is behind its release
      updates · 20:39

      the bootloader is behind its release
      18 pending, 0 security, attended 1 days ago, bootloader 2025-12-08 of 2026-09-25
      ```

      One reason, one message. The 18 pending packages carry **0** security updates, so they
      ride in the retained status and generate no message of their own — the split ADR 0013 D1
      chose, working as intended on the first real reading.

- [x] **The timer's first firing is Mon 2026-10-12 06:44:53** — 06:40 plus a 293-second
      randomized delay — and `apt-daily-upgrade.timer` is at 06:43:48, so the check reads the
      lists shortly after the unattended run has had its chance at them.

Two readings that belong with this, taken the same evening:

| Reading | Value |
|---|---|
| the UI's unit list | holds `platform-updates.timer` and `platform-updates.service` |
| `platform-updates run` on a laptop | exits **1**, and ⚠️ **not where #302 predicted** — with no broker on the laptop it fails at the bus (`MqttError: [Errno 61] Connection refused`) **before** the capability check. The capability refusal itself is pinned by `tests/test_updates_reader.py` and `tests/test_updates_service.py`, and by `check-config` printing `packages no`; it was not observed in this run |
| `apt list --upgradable` | 18 pending, 0 with a security candidate |
| the bootloader | `CURRENT` 2025-12-08, `LATEST` 2026-09-25 — still issue 308's to close |
