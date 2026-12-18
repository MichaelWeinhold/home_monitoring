# Raspberry Pi host — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *Raspberry Pi host*, under #348 and #350. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## Raspberry Pi host

### What is known about halt and RTC wake, as of 2026-10-07

Needed by ADR 0008. Two separate things, and an earlier version of this section ran them
together and got the conclusion wrong.

**The two commands are permitted and parse.** Run by hand by the operator, at the keyboard,
**about three months before 2026-10-07** — `sudo halt` is in no allowlist and a non-interactive
`ssh` has no terminal for a password, so it is the operator's command and not an agent's:

```bash
echo +900 | sudo tee /sys/class/rtc/rtc0/wakealarm
sudo halt
```

`sudo` accepted both and the driver took the write. ⚠️ **Nobody watched for the wake**, and no
record of that cycle survives — the journal is volatile (#196), so there is nothing left to
read. So this establishes that the commands work in the sense of being accepted, and **nothing
about whether the board wakes.**

**The power cycle of 2026-10-06 was an operator restart, not a wake test.** No alarm was armed.
It is recorded here only because it is the one measurement of what the RTC does across a
power-off, read on 2026-10-07:

```
kernel: rpi-rtc soc@107c000000:rpi_rtc: setting system clock to 1970-01-01T00:00:14 UTC (14)
systemd[1]: System time advanced to timestamp on /var/lib/systemd/timesync/clock: Tue 2026-10-06 23:22:33 CEST
systemd-timesyncd[381]: Timed out waiting for reply from [2a03:4000:2:155:3::2]:123 (2.debian.pool.ntp.org).
systemd-timesyncd[381]: Initial clock synchronization to Wed 2026-10-07 09:20:07 CEST.
```

`/proc/uptime` read `771.47` at 09:32:12 CEST, so the board powered on at about **09:19:21**,
and the previous boot was alive until at least **23:22:33** — ten hours down, by hand at both
ends. `cat /proc/driver/rtc` then showed `alarm_IRQ: no` and `alrm_date: 1970-01-01`, and
`/sys/class/rtc/rtc0/wakealarm` was empty.

Two things follow, and only two:

- **The RTC came up at 14 seconds past the epoch**, so it was not counting while the board was
  down. With no backup cell that is expected for a mains-off period, and it is consistent with
  the board having been switched off at the wall. Whether the RTC survives a *halt with the PSU
  live* — the case ADR 0008 D1 depends on — is still untested.
- ⚠️ **For 46 s after boot the clock read 23:22:33 of the previous evening** before NTP corrected
  it. That one needs no further measurement: it happens on any boot after a power-off. Anything
  deciding whether to halt must check that the clock is synchronised first — ADR 0008 D8.

- [x] **The board woke itself. Run 2026-10-07 at 21:34:34 CEST and it passed**, with the PSU
      connected and switched on for the whole window — the condition the cycle above did not
      control for. ADR 0008 is `Accepted` on the strength of it. To repeat it:

      ```bash
      echo +120 | sudo tee /sys/class/rtc/rtc0/wakealarm
      cat /sys/class/rtc/rtc0/wakealarm
      sudo halt
      ```

      ⚠️ **Interactive `sudo`, at the keyboard, with a password — not `sudo -n`.** An earlier
      revision of this item opened with `sudo -k` and wrote the `tee` as `sudo -n`, which
      conflated this measurement with the allowlist proof in the `BRIEFING_WAKE` item below.
      They are separate tests and this one needs no allowlist entry at all: `sudo -n` can only
      succeed once `BRIEFING_WAKE` is installed, so until then it answers
      `sudo: a password is required` and no alarm is ever armed. Attempted that way first on
      2026-10-07 and it failed exactly so, which is how the two got separated.

      Confirm the second line prints a future epoch before halting — an armed alarm that did not
      take is the one state nothing recovers from. On 2026-10-07 `+120` read back as
      `1791401674`, so the driver resolves the relative form into an absolute epoch itself. Then
      leave the board alone for three minutes.

      What was measured on return, with `date`, `/proc/uptime`, `/proc/driver/rtc`,
      `systemd-analyze` and `timedatectl`:

      | What | Measured |
      |---|---|
      | Kernel start after the alarm fired | ~12.6 s — bootloader and firmware, before uptime begins |
      | Boot | `1.710s` kernel + `12.435s` userspace = 14.146 s |
      | `ssh` answering | 29 s after the alarm epoch |
      | `System clock synchronized` | still `no` at uptime 27 s, `yes` at uptime 51 s |
      | RTC across the halt | kept counting — `rtc_date: 2026-10-07`, correct on return |
      | Alarm afterwards | `alarm_IRQ: no`, `alrm_pending: no`, `wakealarm` empty |

      So the alarm fires, the board powers itself back on, the alarm clears itself, and the RTC
      does hold time across a halt when the PSU stays live — which is the case the mains-off
      cycle above left untested. ⚠️ The clock is **not** reported synchronised for the first
      ~51 s even though the RTC had kept it correctly; anything deciding whether to halt must
      wait for that flag, per ADR 0008 D8. The journal was not the witness and could not be —
      `journalctl --list-boots` showed one boot, as #196 describes.

- [x] **The unit is deployed and ticking, confirmed 2026-10-09 at 10:59 CEST.** `production` at
      `b9a5932`, installed by `install.sh`. `pi-sleep.timer` is `active (waiting)` with
      `NEXT 10:59:00 / LAST 10:58:00`, and `pi-sleep.service` reports `Result=success` with
      `ExecMainStatus=0` — so the `Group=briefing` fix from #258 holds and a capability-less
      root does reach its own checkout. The tick's own lines:

      ```
      {"reason": "/var/lib/briefing-agent/sleep-schedule.json does not exist",
       "event": "no sleep schedule is in effect", "level": "info"}
      {"decision": "outside every sleep window", "event": "staying up", "level": "info"}
      ```

      So four things are now observed in production rather than reasoned: the enactor reads the
      schedule path, an absent file means **never sleep** (ADR 0008 D6), the window evaluation
      runs, and the minutely timer fires. `wakealarm` read back empty and nothing was armed.

- [x] **What `install.sh`'s validation can and cannot say about the schedule, settled under
      #289 on 2026-10-09.** The installer runs `pi-sleep check-config` as the **operator**, and
      `/var/lib/briefing-agent/sleep-schedule.json` belongs to `briefing` — so that read fails
      with `[Errno 13] Permission denied` on every deploy, not now and then. Measured at 21:19
      on `production` `dd78f66`, hours after the window in the next item halted and woke the
      board.

      Until #289 it printed `window      none — the host never sleeps`, because the CLI rendered
      the schedule through the same swallow the enactor uses (ADR 0008 D6's inert default) and
      the reason went into an `info` log line instead. With a window configured that was the
      opposite of the truth, which is the failure that matters: somebody promotes, reads it, and
      is surprised when the board halts that night. It now says what it does not know:

      ```
      window      unknown — /var/lib/briefing-agent/sleep-schedule.json could not be read: [Errno 13] Permission denied: '/var/lib/briefing-agent/sleep-schedule.json'
      now         unknown — the enactor reads that file as root, this reader could not
      ```

      ⚠️ **That is not a reason to stop a deploy, and `install.sh` does not stop.**
      `check-config` still exits `0`: the enactor reads the file correctly as root, and the
      schedule is runtime state that no release contains. What still exits `2` is what a release
      can be wrong about — `[briefing] send_at` unreadable in `config.toml`, or a window that
      covers the briefing. → ADR 0008 D10.

      **Do not widen the file's mode, and do not put the operator in group `briefing`, to make
      the line go away.** That trades who may read platform state for a tidier message. To see
      the window as a person, run the check as root, which needs the operator at the keyboard
      because no `sudo` entry pins it:

      ```bash
      sudo .venv/bin/pi-sleep --config config.toml check-config
      ```

- [x] **`pi-sleep.timer` slept and woke the board on its own, end to end. Done 2026-10-09,
      halted 20:40:00 and back at 20:47:14 CEST**, on `production` `df5adef`. What the
      2026-10-07 item above proved by hand, the deployed unit has now done for itself: an
      absolute epoch it computed from a window a person set in the panel, and `halt` from
      inside its own sandbox as root with an empty `CapabilityBoundingSet`. That was the last
      thing #209 was waiting on.

      Every reading below came off the board, and the one that matters came out of the
      **archived journal of the boot that went to sleep** — which is what #196 bought and the
      reason the 2026-10-07 item could not do this.

      | What | Measured |
      |---|---|
      | Window | Friday **20:40 → 20:47**, written through `/power` — `/config/power` since #313 and #337 — and read back from the form |
      | Ticks before it | ten, each `{"decision": "outside every sleep window", "event": "staying up"}`, `wakealarm` empty throughout |
      | The halt | the 20:40:00 tick: `{"wakes": "2026-10-09T20:47", "event": "halting until the window ends", "level": "warning"}`, then `systemd-logind[725]: The system will halt now!` |
      | The witness | `journal-archive.service` stopped **inside** that halt sequence, so the pre-sleep boot `ff9113e0…29e6` became the third directory under `/var/lib/home-platform-journal` |
      | The alarm | `/proc/driver/rtc` on return: `alrm_time: 18:47:00`, `alrm_date: 2026-10-09` — the UTC epoch the enactor wrote — with `alarm_IRQ: no`, `alrm_pending: no` and `wakealarm` empty, so it fired and cleared itself |
      | Kernel start | **20:47:14** — `/proc/uptime` read `20.90` at `20:47:35`, so 14 s of firmware and bootloader after the alarm, before uptime begins |
      | `ssh` answering | 20:47:34, **34 s** after the alarm epoch. ADR 0008 measured 29 s on 2026-10-07; this host reaches `graphical.target`, which the earlier figure did not have to wait for |
      | Boot | `1.904s` kernel + `15.692s` userspace = `17.596s`, `graphical.target` at 15.506 s |
      | The clock across the halt | the wall clock was **correct at uptime 21 s** while `NTPSynchronized` still read `no`, so the RTC held time across a unit-driven halt with the PSU live — ADR 0008 D1's case, now on the deployed path and not only by hand |
      | First tick back | 20:48:01, `outside every sleep window`; `pi-sleep.service` `Result=success`, `ExecMainStatus=0`, `NRestarts=0` |

      ⚠️ **The window was cleared immediately afterwards** — an empty POST to `/power`, after
      which the form reads back unchecked at the 23:00/06:30 defaults. A window left in place
      halts the board again on its next matching night, and **no deploy clears it**:
      `install.sh` never touches `/var/lib/briefing-agent/sleep-schedule.json`. Clearing it is
      part of running this test, not tidying up after it.

      Both writes were `curl` against `127.0.0.1:8080` on the Pi with a hand-written
      `Tailscale-User-Login: claude-session@home-monitoring` header — the route ADR 0005 D7
      sanctions and the *Load the page over the SSH local forward* item already recorded, with a
      login that names the session rather than borrowing the operator's own
      `MichaelWeinhold@github`:

      ```bash
      curl -X POST -H "Tailscale-User-Login: <login>" \
          --data "enabled=on&day=friday&start=20:40&end=20:47" http://127.0.0.1:8080/power
      curl -X POST -H "Tailscale-User-Login: <login>" --data "" http://127.0.0.1:8080/power
      ```

      Both answered `303` to `/power`. The panel is the only writer of that file in normal use;
      these two lines are what a person clicking Save and then clearing the switch would send.

      ⚠️ **The address moved under #313, and again under #337.** The panel is now the Power
      section of the config page, which reads and writes at `/config/power`; `/power` and
      `/config` both answer a `303` there, and neither takes a `POST`. The two lines above are
      left as they were run on 2026-10-09 — to repeat the test today, post to
      `http://127.0.0.1:8080/config/power` instead, with the same body. Both answer `303` to
      `/config/power`.

      **To repeat it**, the procedure below stands unchanged — and it is worth repeating after
      any change to the enactor, the timer, or the host's boot path.

      ⚠️ **Every acceptance reading comes off the disk, and none of them off the network.** This
      host is Wi-Fi only — Ethernet is not permitted here, so `eth0` stays `DOWN` with
      `carrier=0` and no cable changes it — and `wlan0` drops its own association, so a `ping`
      cannot tell a board that woke from a board that never came back. ADR 0008's "29 s to a
      reachable host" measured a reachable host; on this link that is not the same question.
      → *The link this host is on* below. An earlier revision of this item said to fit an
      Ethernet cable first, which was guidance nobody could follow.

      Preconditions, all of which can be met here: the PSU connected and switched on for the
      whole window; nobody touching the board; `journal-archive.service` `active (exited)`,
      because the boot that goes to sleep is the witness and a volatile journal loses it
      otherwise (#196); and `timedatectl` reading `System clock synchronized: yes` before the
      window opens, since the clock gate holds the enactor off until it does.

      ```bash
      sudo .venv/bin/pi-sleep --config config.toml check-config
      systemctl list-timers pi-sleep.timer
      systemctl is-active journal-archive.service
      ls /var/lib/home-platform-journal
      ```

      `check-config` must print the window it read, the briefing time it read out of
      `config.toml`, and whether the current minute is inside a window. **Write down how many
      boot directories that `ls` listed** — the count before the test is half of the oracle.
      Then write a window that opens two minutes from now and closes five minutes after that —
      through `/config/power`, or by hand into
      `/var/lib/briefing-agent/sleep-schedule.json` as the `briefing` user — note the clock time
      it closes at, and leave the board alone for ten minutes.

      ⚠️ Nothing will happen in the first minute after a boot: the clock gate holds the enactor
      off until `System clock synchronized` reads `yes`, which was uptime 51 s on 2026-10-07,
      and that is ADR 0008 D8 working rather than a fault.

      On return, read these five and nothing else. Each one survives a power cycle, so none of
      them needs the link to have come back:

      | Read | What it establishes |
      |---|---|
      | `cat /proc/uptime` beside `date` | the real boot time, as `date` minus uptime. ⚠️ The only honest reading: journal timestamps and `ExecMainStartTimestamp` are the pre-NTP anchor for the first seconds of a boot, and were measured 8.5 minutes and then 8 hours out on 2026-10-09 (ADR 0010 D2) |
      | `ls /var/lib/home-platform-journal` | one boot directory more than before. The archive is written at every *orderly* shutdown, and a scheduled halt is one |
      | `journalctl --directory=/var/lib/home-platform-journal/<the new boot id> -u pi-sleep.service -n 30` | the enactor's own `{"event": "halting until the window ends", "wakes": …}`, which is the boot that went to sleep saying when it expected to be back |
      | `cat /proc/driver/rtc` and `cat /sys/class/rtc/rtc0/wakealarm` | `alarm_IRQ: no`, `alrm_pending: no`, `wakealarm` empty — the alarm fired and cleared itself |
      | `systemctl show pi-sleep.service -p Result -p ExecMainStatus -p NRestarts` | a clean oneshot on the boot that came back |

      Four outcomes. The first three are what a network oracle confuses, and the fourth is what
      it hides:

      | Outcome | What the disk says | What it is |
      |---|---|---|
      | **Woke on time** | a new archive directory holding `halting until the window ends`, and a real boot time within ~15 s of the `wakes` value in it — the firmware and bootloader take about 12.6 s before uptime begins | **a pass** |
      | **Woke on time, `wlan0` did not reassociate** | identical to the row above, once anybody can read it | **also a pass.** ⚠️ A `ping` calls this a failure and sends somebody to the room for nothing |
      | **Did not wake** | nothing readable until the board is powered on by hand; after that, the new archive directory **is** there with the `wakes` value in it, and the real boot time is the moment the button was pressed, well past it | the one genuinely unrecoverable state. ⚠️ **The recovery is the power button, in that room** — which is why `halt` is in no allowlist |
      | **Never halted** | **no** new archive directory, and the board never went down. Read the live `journalctl -u pi-sleep.service`: one of `the clock is not synchronised`, `outside every sleep window`, `the window would cover the briefing` or `the wake alarm did not take` | not a hardware result at all. The test did not run; fix the schedule or the clock and run it again |

      Rows two and three are the pair that matters, because guessing between them is wrong in
      both directions: calling a dead board a pass hides the only failure this test exists to
      catch, and calling a live board dead costs a trip to the power button. They are
      distinguished by one reading — the real boot time against the `wakes` value in the archived
      journal — and that reading is available on the board itself whether or not the network ever
      came back.

      The 2026-10-09 run landed in the first row, and it was read in that order: the third
      archive directory and the 20:47:14 boot time were the verdict, and `ssh` answering was
      only how they were reached. Had `wlan0` not come back, the same two readings would have
      been waiting on the board.

      ⚠️ A deploy on this host can fail for the link's reasons rather than the release's, and the
      response is not the usual rollback. → *Before every promotion to `production`*.

### The link this host is on, measured 2026-10-09

⚠️ **Ethernet is not permitted on this network, so the Pi is Wi-Fi only and stays that way.**
`eth0` is `DOWN` with `carrier=0`, and no cable changes that. Anything here that needs to know
whether the board is alive reads the disk rather than the network, which is what the end-to-end
sleep item above is built on.

`wlan0` associates on 5 GHz and the margin is thin. Four readings on 2026-10-09, CEST:

| When | Signal | Quality | Retry discards |
|---|---|---|---|
| 10:42 | −71 dBm | 39/70 | 8 |
| 10:58 | −81 dBm | 29/70 | 0 |
| 11:41 | −76 dBm | 34/70 | 15 |
| 20:05 | −83 dBm | 27/70 | 13, after three minutes of uptime |

At 20:05 the link carried `rx 43.3 / tx 45.0 MBit/s` on channel 36, and
`iw dev wlan0 get power_save` read `on`. On the 11:28 boot `wpa_supplicant` logged two
`CTRL-EVENT-DISCONNECTED` in twelve minutes, both `locally_generated=1` — `reason=0`, then
`reason=3` — so the board gave up the association itself rather than being deauthenticated by
the access point.

⚠️ **This has already cost two real failures.** It left the host unreachable for twenty minutes
on the morning of 2026-10-09, and it failed an `install.sh` run outright on name resolution.
Both are in *When the Pi went silent, 2026-10-09* below.

**Improving the link is deliberately not this platform's business.** A watchdog that restarts
networking, roaming between access points, and turning that `power_save` off are each a change
to the host's network behaviour, each wants its own measurement, and none of them is needed to
make the sleep test answerable. If the link is to be fixed rather than worked around, that is
its own issue. Nothing above assumes the board or the access point can be moved, because
nothing says they can.

### The Wi-Fi given up on after a failed rekey, measured 2026-10-27

Three drops in the journal — 10:19, 11:02 and 16:58, each in its own boot, the second leaving the board offline for
about six hours — share one sequence on NetworkManager 1.52.1:
`CTRL-EVENT-DISCONNECTED reason=17 locally_generated=1`, then `activated -> need-auth`, then
`no secrets: No agents were available`, then `failed (no-secrets)`. The PSK is stored
system-owned, but a rekey asks a secret agent, none runs on a headless host, and the failure
blocks autoconnect until something activates the connection by hand. No `conf.d` file or
connection setting changes that. An explicit `nmcli connection up` reads the stored PSK — an
assumption until the first recovery is in the journal. That activation is what `pi-wifi.timer` performs. Roaming and `power_save` were left
alone. → #545.

### Hand-applied on 2026-09-30, and undone on 2026-10-01

The first install needed three console changes that were in no git history. They are kept
here because ADR 0004 D2 requires the Pi's state to stay derivable from the tip of
`production` plus this file, and the record of a workaround that has been removed is part
of that. **Nothing here needs doing again.**

- [x] `sudo chmod 711 /home/michi` — made the home directory traversable by every account
      on the Pi so `briefing` could reach the checkout inside it. Reverted to `700` on
      2026-10-01 once the checkout moved to `/srv/home_monitoring`;
      `sudo -n -u briefing test -x /home/michi` is false again, which is the condition
      `install.sh` and the preflight now both refuse on.
- [x] `sudo install -d -o briefing -g briefing -m 700 /home/briefing` — `ExecStart` was
      `uv run`, and `uv` wants a cache under `$HOME`; the account is `--no-create-home`,
      so the unit crash-looped on
      `Failed to initialize cache at /home/briefing/.cache/uv`. Directory removed on
      2026-10-01 — the unit starts `.venv/bin/briefing-agent` and needs no `$HOME`.
- [x] `.env` as `michi:briefing` 640 — the one of the three that stays, and it is no
      longer hand-applied: `install.sh` sets it on every run (#95).

### The move to `/etc/credstore`, 2026-10-27

Under #533, ahead of the promotion that carries #497. The Pi's `.env` held the pre-#496 names:
`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `PLATFORM_BOT_TOKEN`, `PLATFORM_CHAT_ID`, `MQTT_HOST`,
`MQTT_PORT`, `MQTT_USERNAME`, `MQTT_PASSWORD`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`,
`OLLAMA_HOST`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `MS_CLIENT_ID`, `MS_TENANT_ID` and
`TOKEN_ENCRYPTION_KEY`. `MQTT_HOST` and `MQTT_PORT` read `localhost` and `1883`. `OLLAMA_HOST`
(#442) and `MS_TENANT_ID` have no successor.

`/etc/credstore` did not exist. A helper copied to `~/credstore_move.py` was run by the operator
as `sudo /srv/home_monitoring/.venv/bin/python -I ~/credstore_move.py`. It reads `.env` with
`dotenv_values`, creates `/etc/credstore` `root:root 0700`, and writes each non-empty value to its
store `0600` with `O_EXCL`, printing the length and never the value:

```python
import os
import sys
from pathlib import Path

from dotenv import dotenv_values

ENV = Path("/srv/home_monitoring/.env")
STORE = Path("/etc/credstore")
MOVES = {
    "TELEGRAM_BOT_TOKEN": "agent.telegram-bot-token",
    "PLATFORM_BOT_TOKEN": "notifier.telegram-bot-token",
    "MQTT_USERNAME": "platform.mqtt-username",
    "MQTT_PASSWORD": "platform.mqtt-password",
    "TOKEN_ENCRYPTION_KEY": "agent.token-encryption-key",
    "ANTHROPIC_API_KEY": "agent.anthropic-api-key",
    "GEMINI_API_KEY": "agent.gemini-api-key",
    "GOOGLE_CLIENT_ID": "agent.google-client-id",
    "GOOGLE_CLIENT_SECRET": "agent.google-client-secret",
    "MS_CLIENT_ID": "agent.ms-client-id",
}

if os.geteuid() != 0:
    sys.exit("run it with sudo")
env = dotenv_values(ENV)
STORE.mkdir(mode=0o700, exist_ok=True)
os.chown(STORE, 0, 0)
STORE.chmod(0o700)
for key, store in MOVES.items():
    value = (env.get(key) or "").strip()
    target = STORE / store
    if not value:
        print(f"skip  {store}: {key} is empty in .env")
        continue
    if target.exists():
        print(f"keep  {store}: already stored, not overwritten")
        continue
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(value)
    print(f"wrote {store}: {len(value)} characters")
```

```
wrote agent.telegram-bot-token: 46 characters
wrote notifier.telegram-bot-token: 46 characters
wrote platform.mqtt-username: 8 characters
wrote platform.mqtt-password: 8 characters
wrote agent.token-encryption-key: 44 characters
skip  agent.anthropic-api-key: ANTHROPIC_API_KEY is empty in .env
skip  agent.gemini-api-key: GEMINI_API_KEY is empty in .env
skip  agent.google-client-id: GOOGLE_CLIENT_ID is empty in .env
skip  agent.google-client-secret: GOOGLE_CLIENT_SECRET is empty in .env
skip  agent.ms-client-id: MS_CLIENT_ID is empty in .env
```

The old `production` ignores `/etc/credstore`, so nothing running changed. The Pi's
`config.toml`, fed to main's `load_config` on the laptop and deleted after, failed with
`route 'triage' names 'gemini:gemini-flash-latest', and [llm.terms] declares no terms for
'gemini'`. With `"gemini" = "paid"` (the operator confirmed the paid tier) and the two chat IDs,
it validated. Old `production`'s `Config` is `extra="forbid"` with neither table, so those edits
wait for the promotion.

### The promotion of `556d773`, 2026-10-27

Under #544, PR #543. Before it, `sudo -n -l` listed all seven `platform-metrics.service`
entries, and the preflight failed only at check 6, on the new `.venv/bin/platform-metrics`.

After `git pull`, `config.toml` was copied with `cp -p` and the three tables were appended by a
script fed to `.venv/bin/python -I -` over `ssh` stdin. It read both chat IDs from `.env` with
`dotenv_values`, refused if any table was already there, and printed no value. Both chat IDs
are the same: in a private chat, the chat ID is the operator's own user ID, whichever bot sends.

```
appended [telegram], [notifier], [llm.terms]; parses; chat ids differ: False
```

`install.sh` exited `0` with the two expected notes, `.env` still present and `window unknown`
from `pi-sleep check-config`, and ended `… installed from /srv/home_monitoring and running`.

At 16:58:02 the link dropped before the units could be read: a rekey handshake failed,
NetworkManager asked for a new key, `no secrets: No agents were available`, and it never retried
`Burli-Antenne`. The operator power-cycled the board at 17:01. → #545.

On the boot that followed, every unit was `active`, `Result=success`, `NRestarts=0`, with no
warning in the journal. The operator then approved `rm .env ~/credstore_move.py` and moving the
rollback copy out of the checkout to `~/config.toml.before-497`. Preflight after:

```
4 ok   [operator] /srv/home_monitoring is a clean production checkout at 556d773
5 ok   [briefing] user briefing exists and can write /var/lib/briefing-agent
6 ok   [briefing] briefing can traverse /srv/home_monitoring, read config.toml and execute … platform-metrics …
```

A refused `sudo -n ls -l /etc/credstore` from the session at 16:53 reached the platform chat
as a sentinel alert; that is the sentinel working, and the store listing needs password sudo.

### The promotion of `fe85555`, 2026-10-29

Under #601, PR #600, attended by the operator from the #575 walk. It carried #498 (one
system user per unit) and #545 (`pi-wifi`). No `config.toml` key changed.

Before it, the preflight at `556d773` passed checks 1–4 and failed check 5 with `rp5 has no
user platform-metrics`, which the promotion was to create. The sudoers allowlist was
re-installed first (`docs/pi-history/ssh-and-sudo.md`).

The first `install.sh` created the users and stopped where `docs/pi-history/unit-users.md`
says it does:

```
install: creating the group home-platform, which may read the checkout and nothing else
install: adding briefing to home-platform, which is how it now reaches the checkout
install: creating the service account platform-ui
install: creating the service account platform-notifier
install: creating the service account platform-sentinel
install: creating the service account platform-metrics
install: creating the service account platform-updates
install failed: /var/lib/briefing-agent/metrics.db is still in the agent's directory, …
```

The operator then ran that file's block at the board, as written, with password `sudo`. Every
`mv` succeeded, so each of the six files existed. The second `install.sh` ended `… installed
from /srv/home_monitoring and running`, now including `pi-wifi.timer`. Every unit started at
14:44 with `NRestarts=0`, under its own `User=`. Preflight after:

```
4 ok   [operator] /srv/home_monitoring is a clean production checkout at fe85555
5 ok   [units]    6 unit users exist, each can write its own state directory under /var/lib, and none can enter one not shared with it
6 ok   [units]    every unit user can traverse /srv/home_monitoring, read config.toml and execute its own entry point … — permissions only, no contents
```

The polkit matrix from `docs/MANUAL_STEPS.md`, *1. The sudoers allowlist*, **Verify**, was
asked for `platform-ui.service`'s own `MainPID`. It was run as a copied script, because a
pasted one-liner wrapped in the operator's terminal:

```
briefing-agent.service start 0
briefing-agent.service stop 0
briefing-agent.service restart 0
platform-ui.service restart 0
platform-ui.service stop 2
mosquitto.service stop 2
```

That is the pass, and the first measurement of the grant with `platform-ui` as its subject.
`systemd-analyze security` read the same as before, 5.8–5.9 for the services and 6.2 for the
root units including `pi-wifi`, because it does not score which non-root user a unit runs as.

## Raspberry Pi host, the opening, before #349 reshaped it

The section's opening and its boxes, verbatim.

The deployment checkout is **`/srv/home_monitoring`**, owner `michi`, group `briefing`,
mode 750 — the operator pulls and runs `install.sh`, the service user reads, nobody else
gets in. It is deliberately **not** under a home directory: the unit runs as `briefing`,
`/home/michi` is `drwx------`, and a checkout below it is a unit that enables cleanly and
can never start. → #86, and ADR 0004 D3 for the check that now catches it.

**`install.sh` provisions the rest of it**, so this section is short on purpose (#95). It
creates the service account, lets it into the checkout, sets `.env` to
`<owner>:briefing` 640, makes `config.toml` group-readable, creates the state and journal
archive directories with the right owner, and keeps the Python interpreter out of a home directory
by pointing `UV_PYTHON_INSTALL_DIR` at `/opt/uv/python`. ⚠️ That last one is not
cosmetic: this project pins Python 3.12 and Debian 13 ships 3.13, so `uv` downloads its own
interpreter — by default under `~/.local/share/uv/`, where the service account cannot reach
it. The unit then dies with `203/EXEC` at the next restart, which is what happened on
2026-10-01 (#107). What it will **not** do is widen a home directory: given
a checkout it cannot let the service account into, it names the directory that blocks it
and stops. So the boxes below are the two things a script cannot do — put the first copy
of the code and a credential on the machine — and the values only a person can decide.

- [x] `uv` installed for the login user. 0.10.8 at `/home/michi/.local/bin/uv`,
      confirmed on 2026-09-30 under #52. ⚠️ It is **not** on the `PATH` a
      non-interactive `ssh` command gets, so `ssh <alias> 'uv sync'` fails with
      `command not found` while the same line typed into an interactive shell works.
      Use the absolute path `scripts/pi_preflight.py` prints. `install.sh` needs it;
      the running unit does not, because `ExecStart` is `.venv/bin/briefing-agent`.
- [x] Create the deployment checkout and check out `production`. It holds the real
      `config.toml` and `.env` — both gitignored, so `git pull` leaves them alone.
      Done 2026-10-01 under #86:
      ```bash
      sudo install -d -o michi -g michi /srv/home_monitoring
      git clone -b production <this repository> /srv/home_monitoring
      ```
      That path is what `HOME_MONITORING_PI_ROOT` names. The group and the mode did not
      have to be right — `install.sh` set them to `briefing` and 750, and
      `/srv/home_monitoring` is `michi:briefing 750` today. `nobody` cannot traverse it;
      `briefing` can.
- [x] Carry `config.toml` and `.env` over from the old checkout. Done 2026-10-01. `cp -p`
      left `.env` as `michi:michi` 640, which `briefing` could not read, and `install.sh`
      repaired it to `michi:briefing` 640 on the same run — the modes genuinely did not
      have to be right.
- [x] Remove the old checkout at `/home/michi/home_monitoring`. Done 2026-10-01, with
      `HOME_MONITORING_PI_ROOT` repointed at `/srv/home_monitoring`. It is replaced, not
      kept beside the new one — a second checkout on the Pi is exactly what ADR 0004 D4
      refuses to let a default guess at.
- [x] Generate the at-rest key and put it in `.env` as `TOKEN_ENCRYPTION_KEY`. Done
      2026-09-30 with `openssl rand -base64 32` on the Pi, which is what is installed
      there; the value was never displayed.
- [x] Set `latitude` / `longitude` in `config.toml`. Munich, `48.1372, 11.5756`, stands as
      the home location by the operator's choice on 2026-10-10 (#303) — the value already
      on the Pi. Real home coordinates, if they ever replace it, stay out of every tracked
      file.
- [x] Confirm the Pi's timezone matches `[general] timezone` (`Europe/Berlin`). The agent
      logs the timezone it resolved at startup; `timedatectl` is what confirms the host's.
      Confirmed 2026-10-07: `Time zone: Europe/Berlin (CEST, +0200)`, `RTC in local TZ: no`,
      `System clock synchronized: yes`, `NTP service: active`. The RTC running UTC is what
      ADR 0008 D3 writes the wake alarm against.
- [ ] Fit the official RTC backup cell and set `dtparam=rtc_bbat_vchg=3000000` in
      `/boot/firmware/config.txt`. `/sys/class/power_supply/` is empty and no charge voltage is
      set, so there is no cell today, and on 2026-10-07 the RTC was measured coming up at
      `1970-01-01T00:00:14` after an overnight power-off — expected without a cell, and the
      reason this is worth doing. ⚠️ Needed by ADR 0008 only for a schedule to survive a **mains
      cut** — not for the wake itself, which was observed working without a cell on 2026-10-07,
      the RTC having kept correct time across a halt with the PSU live. → *Halt and RTC
      wake* below.

## Moved under #548, 2026-10-27

Verbatim from `docs/MANUAL_STEPS.md`, *Raspberry Pi host*, as it stood at `5b15f19`.

Five stores are in place since 2026-10-27; there is no `[broker]`, and no `.env` on the Pi.
- [x] `config.toml` carries `[telegram] chat_id`, `[notifier] chat_id` and `[llm.terms]
      "gemini" = "paid"` since the promotion of `556d773`. The copy from before it is
      `~/config.toml.before-497`, for a rollback past #497.
      → `docs/pi-history/raspberry-pi-host.md`, *The promotion of `556d773`, 2026-10-27*.
