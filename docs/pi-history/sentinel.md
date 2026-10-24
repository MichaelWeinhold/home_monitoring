# The sentinel's sudoers entries and its first alert

Moved verbatim from `docs/MANUAL_STEPS.md`, a section of its own, under #405. → ADR 0016 D2.
What is still true on the host is stated there; this is the record of how it got that way,
kept for whoever follows a pointer here. It is not required reading.

## The sentinel's sudoers entries and its first alert

**ADR 0015 D4 and D6, built under #311, on the Pi since 2026-10-22.**
`platform-sentinel.service` follows the whole journal at `CRITICAL` and worse and publishes a
`Notification` per fault, collapsing a repeat of the same message from the same source for
fifteen minutes. It was the first new platform unit since the allowlist was written, so it
needed seven new sudoers lines before the promotion that carried it — and the order the
sudoers section prescribes wants them installed *before* the pull that brings their text to
the Pi, which is the trap the first entry below is about.

- [x] **Re-install the sudoers file before the promotion that carries #311.** The lines
      are already in *SSH and sudo on the Pi* above, under `BRIEFING_UNIT` and
      `BRIEFING_CTL`. Use the same route as every other change to that file —
      `visudo -c -f` on the staged copy first, then install it — and read it back with:

      ```bash
      sudo -n -l | grep sentinel
      ```

      That must show the unit install into `/etc/systemd/system/platform-sentinel.service`
      and the six verbs `enable`, `reenable`, `disable`, `start`, `stop`, `restart`, each
      pinned to `platform-sentinel.service` by name.

      Done 2026-10-22 14:51 +0200 under #388, from a draft produced on the laptop and sent
      over — see *When the block is not in the Pi's checkout yet* in *SSH and sudo on the
      Pi*. All eight occurrences are present, `sudo -n -l <command>` answers permitted for
      each of the three sentinel calls `install.sh` makes, and `sudo visudo -c` parsed all
      seven files afterwards.

      ⚠️ **`sudo -n -l | grep -c sentinel` returns `1` on a correct install, and reads as a
      missing entry.** `sudo -n -l` prints each `(root) NOPASSWD:` set as **one** line, so
      `grep -c` counts that line and not the entries in it. The box above says `grep`; the
      count that answers is `grep -o platform-sentinel.service | wc -l`, which is **8** —
      one `install` plus six verbs, the eighth occurrence being the install's target path.
      Measured on 2026-10-22 after a paste of the five install commands came back reading
      `1` and was read as a failure for several minutes. The one-line warning this left is
      in *SSH and sudo on the Pi*, under **Verify**.

      ⚠️ **`sudo -k` is not what makes that listing trustworthy.** `010_global-tty` sets
      `timestamp_type=global`, so the warning about a live timestamp applies to
      `install.sh` completing, not to the listing — `sudo -n -l` answered identically after
      `sudo -k`. What `sudo -k` guards is a later `sudo -n <command>`.

- [x] **After the deploy, #311's *Done when*: one `logger` line produces one Telegram
      message.** Run on 2026-10-24 on `production` c153fc7, with
      `platform-sentinel.service` reading `ActiveState=active`, `SubState=running`,
      `NRestarts=0`:

      ```bash
      systemctl show -p ActiveState,SubState,NRestarts platform-sentinel.service
      logger -p user.crit "sentinel test"
      ```

      | CEST | What happened | What arrived |
      |---|---|---|
      | 10:04:45 | journal entry, `michi[1657]: sentinel test` | — |
      | 10:04:46.19 | sentinel published | `kernel: sentinel test`, body `sentinel test` and `critical · 08:04:45` |
      | 10:14:44 | the identical line again, `michi[2064]`, 9 min 59 s later | **nothing** |
      | 10:20:14.71 | the window opened at 10:04:46 closed at 10:19:46 | `kernel: sentinel test — 1 more`, body `1 more like this in the 15 minutes after the first.` |

      All three parts hold: one message for one fault, none for the repeat inside the
      window, and the `1 more` follow-up after it. The title says `kernel` because
      `logger` writes with no unit and `source()` falls back to it. The follow-up came
      28 s after the window closed, which is the 30 s re-check in `Sentinel._next`, so it
      does not need other journal traffic to fire.

      ⚠️ **A collapsed record logs nothing, so "no message arrived" does not distinguish
      a working collapse from a sentinel that never saw the line.** `_publish` is what
      writes `the journal reported a fault`, and a repeat inside the window only
      increments a counter. The second line was confirmed by reading the journal it was
      written to, not the chat it did not reach:

      ```
      2026-10-24T10:04:45+02:00 rasperypi5 michi[1657]: sentinel test
      2026-10-24T10:14:44+02:00 rasperypi5 michi[2064]: sentinel test
      ```

      and the sentinel's own two lines, nineteen minutes apart with nothing between them:

      ```
      {"title": "kernel: sentinel test", "event": "the journal reported a fault", "level": "warning", "timestamp": "2026-10-24T08:04:46.193549Z"}
      {"title": "kernel: sentinel test — 1 more", "event": "the journal reported a fault", "level": "warning", "timestamp": "2026-10-24T08:20:14.710170Z"}
      ```

      Read before being copied here, as ADR 0015 requires of journal text that leaves the
      host.

### Two readings beside the test

**The alert's times are UTC and say so nowhere.** The journal put the fault at
`2026-10-24T10:04:45+02:00` and the Pi's clock read 10:07 CEST, while the message said
`sentinel · 08:04` and `critical · 08:04:45`. Both are a UTC-aware datetime rendered
`%H:%M` with no zone: `notify/format.py`, in `render`, and `sentinel/watch.py`, in `alert`.
Every time in the UI goes through `.astimezone()` first. `format.py` is the notifier's, so
this predates the sentinel and reaches every Telegram notification; the sentinel is the
first one that quotes a fault time worth correlating against a journal. → #407.

**The unit restarted after the deploy, and not from a fault.**
`ExecMainStartTimestamp` read `Thu 2026-10-22 16:36:03 CEST` with `NRestarts=0`, where the
deploy at 15:05:27 had started it — so something ran `systemctl restart` about ninety
minutes later. `NRestarts` counts automatic restarts after failure only, so on its own it
would have read as untouched since the deploy. Two sessions were working in parallel that
afternoon.

One `bus disconnected` in the two days after the deploy, a
`MqttCodeError [code:128]` at 08:02:13 UTC on 2026-10-24, reconnected one second later.
