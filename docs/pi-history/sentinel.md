# The sentinel's sudoers entries and its first alert

Moved verbatim from `docs/MANUAL_STEPS.md`, a section of its own, under #405. → kit ADR 0010, D2.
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

## The crit lines fifteen days of journal held

**ADR 0015 D4's open question, counted on 2026-10-24 under #360.** The ADR shipped
D4's four thresholds as placeholders "until a real week of the Pi's crit lines has
been counted", and #360 waited on the sentinel having run for a week. It never needed
to. ADR 0011's archive under `/var/lib/home-platform-journal` holds thirteen boots
reaching back to 2026-10-09, and `journalctl -p 0..2` reads a crit line out of a boot
whether a sentinel watched it or not. Fifteen days were already on the disk, so the
count was a quarter of an hour rather than a week of waiting.

**What was run**, after `scripts/pi_preflight.py` 7/7 at 11:12 CEST:

```bash
for d in /var/lib/home-platform-journal/*/; do
    journalctl --directory=$d -p 0..2 --no-pager
done
journalctl -p 0..2 --no-pager
```

**Coverage.** The thirteen archived boots and the two live ones run from 2026-10-09
10:31:30 CEST to the reading, continuous but for a seven-minute gap between 20:40 and
20:47 on 2026-10-09. They hold **61,993 records** at every priority. Five are at `0..2`:

| When (CEST) | Boot | Priority | The line |
|---|---|---|---|
| 2026-10-09 20:05:03 | `ff9113e0` | alert | `michi : a password is required ; COMMAND=/usr/bin/ls -ln /var/lib/home-platform-journal/…` |
| 2026-10-10 11:52:08 | `998e0d45` | alert | `michi : a password is required ; COMMAND=/usr/bin/ls -l /var/log/unattended-upgrades/` |
| 2026-10-11 13:44:18 | `38a954f9` | alert | `michi : a password is required ; COMMAND=/usr/bin/ls` |
| 2026-10-22 15:00:57 | `b586e04f` | alert | `michi : a password is required ; USER=briefing ; COMMAND=.venv/bin/check-broker` |
| 2026-10-22 15:02:45 | `b586e04f` | alert | `michi : a password is required ; COMMAND=/usr/bin/systemctl start platform-updates.service` |

The live journal holds two more, both `michi[…]: sentinel test` from the verification
above on 2026-10-24. Every line here was read before being copied, as ADR 0015
requires of journal text that leaves the host.

**All five are the same fault, and it is not a fault.** `sudo: a password is required`
is ADR 0018's allowlist refusing a command outside it — a session reaching for `ls`, or
for a `systemctl` verb it does not hold. In fifteen days the kernel wrote no
undervoltage, no OOM kill and no filesystem error, and no daemon wrote anything at
`0..2` at all. Not one of the faults D4's thresholds were sized for occurred. All five
are also at priority **1**, alert, and not 2.

### The four numbers stand, uncounted rather than confirmed

- **`REPEAT` = 15 minutes.** No key repeated inside fifteen minutes anywhere in the
  window. The five lines are days apart but for the 2026-10-22 pair, and those are two
  different commands. Nothing in fifteen days argues for a different window; what the
  window does is established by the synthetic test above, not by this count.
- **`CAP` = 10 per `CAP_WINDOW` = 10 minutes.** The busiest ten minutes in fifteen days
  held **two** messages, and only because two different denials fell 1 min 48 s apart.
  The cap sits five times above the observed peak and was never approached. As #360 put
  it, that argues the cap is irrelevant rather than that it is right — and irrelevant is
  what a backstop should be. Moving it down toward the observed traffic would only risk
  clipping the storm nobody has seen yet.

So the constants in `home_platform.sentinel.watch` are unchanged, and the honest reading
is not "the placeholders are correct" but "fifteen days produced nothing that can size
them". A second count is worth taking only once a real fault has arrived.

### What the count did find: the collapse key cannot collapse a sudo denial

`key()` is `(source(record), DIGITS.sub("#", record.message))`, and the digit mask
reaches the message but **not** the unit. These five records carry `_SYSTEMD_UNIT` of
`session-8.scope` and `session-24.scope` — every ssh login gets a fresh scope, so the
unit half of the key changes on every login even when the message is identical.

The one thing this host logs at `0..2` is therefore the one thing D4's collapse cannot
collapse. Two identical denials from two sessions are two keys and two messages, and
`— n more` can only ever fire for a repeat inside a single login. It has not bitten
yet: no sudo denial has occurred since the sentinel started at 16:36:03 on 2026-10-22,
so the path has never run against real traffic in production, and the cap bounds it at
ten either way. → #422.

Fixed under #422 the same day, before the path ever ran in production: `key()` masks the
digits in the source as well, so `session-8.scope` and `session-24.scope` are one key.
D4 was implemented as intended rather than amended — no platform unit name carries a
digit, so nothing else collides, and `user@1000.service` becomes `user@#.service`. The
alert title still names the login that opened the window, which is the record the
operator has to go and look at.

## The watchdog's first demonstration

**#449's last *Done when*, run on 2026-10-26 on `production` cf1fc8a**, the promotion of
#465 under #477, after `scripts/pi_preflight.py` 7/7 shortly before the freeze, with all
four long-running units `active/running restarts=0` since 14:13. Nothing was switched on
by hand first: `notification-rules.json` did not exist — `sudo -n -u briefing test -e
/var/lib/briefing-agent/notification-rules.json` answered absent at 14:05, before the
deploy — so `loaded()` returned `Rules()`, whose `allowed` is every rule, and `restarts`
was on from the first poll. systemd read the units as installed:

| Unit | `WatchdogUSec` | `StartLimitIntervalUSec` | `StartLimitBurst` |
|---|---|---|---|
| `briefing-agent.service` | 3min | 5min | 5 |
| `platform-ui.service` | 2min | 5min | 5 |
| `platform-notifier.service` | 2min | 5min | 5 |
| `platform-sentinel.service` | 2min | 5min | 5 |

`platform-ui` was the unit frozen: its interval is the short one, and freezing it stops
neither the sentinel that notices the restart nor the notifier that delivers it. The
operator typed the freeze, since it is outside the allowlist:

```bash
sudo systemctl kill -s STOP --kill-whom=main platform-ui.service
```

| CET | What happened |
|---|---|
| 14:39:47 | `MainPID=13033`, `NRestarts=0`, started 14:13:46 |
| 14:40:20 | `Sent signal SIGSTOP to main process 13033 (platform-ui) on client request.` |
| 14:41:48 | `Watchdog timeout (limit 2min)!`, `Killing process 13033 (platform-ui) with signal SIGABRT.`, `Failed with result 'watchdog'.` |
| 14:41:58 | `Scheduled restart job, restart counter is at 1.` — `RestartSec=10` |
| 14:41:59 | pid 21131: `bus connected`, `platform ui ready`, `Started platform-ui.service` |
| 14:42:18 | sentinel: `{"title": "platform-ui.service restarted on its own", "event": "a unit restarted on its own", "level": "warning"}` |

One Telegram message arrived, confirmed by the operator, and the sentinel's journal held
nothing further in the 75 seconds after it. All three parts hold: systemd
killed a wedged unit inside its `WatchdogSec=`, `NRestarts` rose from 0 to 1, and the
rise produced exactly one alert. It was `warning` and not `critical` because the unit was
already running again at the sentinel's next 30-second read.

⚠️ **The kill came 88 s after the freeze, not 120 s.** The interval runs from the last
`WATCHDOG=1`, and `Keepalive` sends at most once per half interval, so a freeze lands
between 60 s and 120 s before the kill.

⚠️ **The freeze cannot come from a session.** The process belongs to `briefing`, so a bare
`kill -STOP` from the operator's login is refused by the kernel, and the `systemctl kill`
that works is in no allowlist. The session's attempt at 14:39:48 was refused, and that
refusal is itself an alert-priority line: the sentinel published it as `the journal
reported a fault` with the title `session-143.scope: michi : a password is required ; …
COMMAND=/usr/bin/systemctl kill -s STOP --kill-whom=main platform-ui.service` — the kind of
line that count found five of. → *The crit lines fifteen days of journal held*, above.

### What the same afternoon settled about the rules file

**The running sentinel picks up a rules change without a restart.** The operator saved a
switch on `/config/notifications` at about 14:45 CET and the sentinel logged it 18 seconds
into the minute, with `ExecMainStartTimestamp` unmoved and `NRestarts` still 0:

```
{"event": "the notification rules changed, so the watch restarts", "level": "info", "timestamp": "2026-10-26T13:45:18Z"}
```

That closes the box *The sentinel's sudoers entries and its first alert* carried for it.

**The pre-#449 migration warning described something that did not happen here.** It said a
`notification-rules.json` saved before #449 would list only `log_level`, leaving `restarts`
reading off after the promotion, and told the reader to switch it on once. On this host the
file was absent at promotion time, so the opposite held and the alert above arrived unaided.
The file that exists now is the 14:45 save, and it turned `restarts` **off** on purpose —
the operator's words, "i had turned it of cause i dont need it now". Read back over the
loopback route the same afternoon, `/config/notifications` had `log_level` checked and
`restarts` not. The warning is replaced in `docs/MANUAL_STEPS.md` by that state, so that no
later session reads the old instruction and reverses the operator's choice.

**The UTC warning is retired.** *Two readings beside the test* above recorded notification
times rendered in UTC with no zone marker, and #407 fixed it: `accda1f` is on `production`,
and `sentinel/watch.py` formats with `record.at.astimezone()`. Measured here — the restart
alert published at 14:42:18 CET read `sentinel · 14:42`, and the sudo refusal at 14:39:48
CET read `alert · 14:39:47`. Both local, no two-hour offset, so the warning in
`docs/MANUAL_STEPS.md` went with it.

## Moved under #548, 2026-10-27

Verbatim from `docs/MANUAL_STEPS.md`, *The sentinel's sudoers entries and its first alert*, as it stood at `5b15f19`.

**A rules change is picked up without a restart**, proven on 2026-10-26: a switch saved
on `/config/notifications` at 14:45 had the sentinel log `the notification rules changed,
so the watch restarts` at 14:45:18 CET, and the unit never restarted.

**The watchdog is proven on the Pi since 2026-10-26.** A frozen `platform-ui` was killed
by systemd inside its `WatchdogSec=`, restarted, and its `NRestarts` rise produced exactly
one `… restarted on its own` message. → #449.
