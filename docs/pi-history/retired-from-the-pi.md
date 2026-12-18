# Retired from the Pi — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *Retired from the Pi*, under #348. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## Retired from the Pi

Done on 2026-09-30 under #52. It is recorded because ADR 0004 D2 requires the Pi's state
to stay derivable from the tip of `production` plus this file. Nothing here needs doing
again.

- [x] `radio-listener.service`, `telegram.service` and `grafito.service` stopped and
      disabled, their unit files deleted from `/etc/systemd/system/`, `daemon-reload`
      after. `grafito` had been failing on every boot since its binary was deleted, and
      it wanted to bind `0.0.0.0:1111`.
- [x] `/home/michi/Develop/RasperyPi` and the 337 MB `/home/michi/go` module cache
      removed. 741 MB reclaimed; the card sits at 20%.
- [x] The three files those services needed that exist in **no** git history — `.env`,
      `.deploy.env` and `radio-listener/.env`, all gitignored or untracked — copied to
      `~/rasperypi-backup-20260930/` (mode 700) before the delete.
- [x] Reissue or confirm unused the Telegram token in that backup, then delete the
      directory. `AGENTS.md` requires the platform notifier to use its own bot, so
      nothing here should be reused as-is. **Done on 2026-10-09 under #286**, three Asks
      run from the laptop on an explicit yes each. No command printed a token, a bot id or
      a value:

      1. **Which bot it was.** A script read the live `/srv/home_monitoring/.env` and the
         backup and printed key names and `same`/`different` only. `env` and
         `radio-listener.env` each held one Telegram token, the **same** bot, and it was
         `different` from both `TELEGRAM_BOT_TOKEN` and `PLATFORM_BOT_TOKEN`, so revoking
         it could not touch either live bot. The operator named it as the retired lottery
         bot and **deleted it in BotFather**.
      2. **That it is dead.** `getMe` with the backup token, printing the HTTP status only:
         **`401`** for both files at 22:37. ⚠️ It took retries: about one TLS connection in
         three from the Pi to `api.telegram.org` was reset, and IPv6 to it did not answer at
         all, while `curl -4` answered in 0.09 s.
      3. **The deletion**, by name, with `rmdir` to fail loudly on anything unaccounted for:

         ```bash
         ssh rp5 'cd ~/rasperypi-backup-20260930 && rm deploy.env env radio-listener.env radio-listener-q && cd ~ && rmdir rasperypi-backup-20260930'
         ```

         Exit `0`, and `ls` answers `No such file or directory`. At 22:58
         `platform-notifier.service` and `briefing-agent.service` were both `active` with
         `NRestarts=0` — the check that the wrong bot was not revoked.

      ⚠️ **`deploy.env` held a second credential the audit did not know about:
      `BSR_USERNAME` and `BSR_TOKEN`**, a Buf Schema Registry token. The operator confirms
      only the retired `RasperyPi` stack used it. It is **not revoked** at buf.build, which
      is the operator's call; deleting the file ended the copy on the Pi, not the token.
- [x] `mosquitto` left running — the platform bus needs it (ADR 0002).
- [x] `rpcbind` on `0.0.0.0:111` left enabled, rather than swept up with the rest. It was
      examined under #195 and **removed on 2026-10-09 under #282** — *nfs-common and
      rpcbind* below.
- [x] `cockpit.socket` on `[::]:9090` was left enabled here, and that decision was
      reversed on 2026-10-06 — Cockpit is **removed**, packages and all, under the
      **Cockpit** section below. → #64.
