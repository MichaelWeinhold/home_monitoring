# 36. A timer starts `pi-wifi` every five minutes to re-activate an abandoned Wi-Fi

- **Status:** Proposed
- **Date:** 2026-12-21
- **Issue:** #765

In the context of a Pi whose Wi-Fi NetworkManager abandons for good after a failed rekey,
facing a recoverer that has worked since #545 but was never decided in writing and is
started 1,440 times a day, we decided for #545's confined root oneshot started by a timer
every five minutes, and against the minutely timer, a NetworkManager dispatcher hook and
a NetworkManager setting, to achieve a recovery that cannot be missed at a fifth of the
starts and journal lines, accepting about three minutes offline per lockout instead of
about seventy seconds.

## Context

- **A failed rekey leaves the Wi-Fi down until something outside NetworkManager acts.**
  `CTRL-EVENT-DISCONNECTED reason=17` is followed by
  `activated -> need-auth -> failed (no-secrets) -> disconnected`, and the no-secrets
  failure blocks autoconnect until a secret agent registers, which a headless host never
  has. `autoconnect-retries` and `auth-retries` do not touch that block. Read in #545,
  2026-10-27, off the archived boots of that day; one drop left the board offline for
  almost six hours.
- **An explicit `nmcli connection up` clears the block**, reading the system-owned PSK
  without an agent. #545 assumed it; the archive has confirmed it six times since.
- **#545 chose a timer without a written reason.** It named "a dispatcher hook or a timer"
  as candidates, and PR 554 shipped a minutely timer. `pi-wifi` has had no ADR (#580,
  running list, item 8), and its rate is that list's item 3.
- **Every lockout since `pi-wifi` exists was recovered by its first attempt**, in 36 to
  92 s, about 70 s on average: the 30 s grace plus the wait for the next minute. Six
  lockouts, from 2026-10-30 to 2026-12-18, read on 2026-12-21 from the 14 retained boots,
  which hold nothing from 2026-11-01 to 2026-12-16.
- **One outage of another kind changed nothing under `pi-wifi`.** On 2026-12-19,
  10:10–10:18, just after a boot, the access point was not found on either band
  (`ssid-not-found`). NetworkManager kept retrying by itself and came up at 10:18:09;
  `pi-wifi`'s four attempts between 10:12 and 10:15 each failed. Read the same day.
- **The two minutely timers write most of the journal.** `pi-sleep` and `pi-wifi` wrote
  5,055 of the 8,403 lines of the full boot of 2026-12-19, 60%; `pi-wifi` alone writes
  about 4,300 lines a day and costs 0.23 s of CPU per start. Read in #580, Stage 1.
- **NetworkManager already starts its dispatcher about 50 times a day**, on every DHCP
  renewal, activation and connectivity change. NetworkManager is 1.52.1,
  `NetworkManager-dispatcher.service` is enabled and D-Bus activated, and `dispatcher.d/`
  holds no script. In both lockouts read in full (2026-10-30 19:29, 2026-12-18 13:36) the
  dispatcher was still running from a DHCP renewal 5–6 s earlier, so no new start was
  logged, and **the archive cannot show whether a `down` was dispatched at a lockout.**
- **The Pi is not yet in daily use**, and nothing time-critical depends on it being
  reachable within minutes. The operator, 2026-12-21, in #765.

## Decision

### D1 — `pi-wifi` is a confined root oneshot that activates a `disconnected` Wi-Fi

`pi-wifi.service` reads `nmcli device status`. When a `wifi` device is `disconnected`, it
waits 30 s and reads again; when the device is still `disconnected`, it runs
`nmcli --wait 25 connection up uuid <id>` on each autoconnect Wi-Fi profile, best priority
first, until one comes up. Any other device state is left to NetworkManager.

It runs as root, because NetworkManager lets uid 0 activate a connection over D-Bus
without a polkit rule, and with `CapabilityBoundingSet=` empty, `NoNewPrivileges=`,
`ProtectSystem=strict`, `ProtectHome=`, `PrivateTmp=` and no writable path, so that root
can do nothing else. The 30 s grace tells a lockout from NetworkManager's own retry.
Whether it stays root is #580's running list, item 1, and not this ADR's question.

### D2 — A timer starts `pi-wifi` every five minutes, and the sentinel allows it fifteen

`pi-wifi.timer` runs `OnCalendar=*:0/5`, and `sentinel.timers.LIMITS` allows
`pi-wifi.timer` 15 minutes before it reports the timer overdue.

A timer is what makes a missed recovery impossible: a failed `nmcli connection up`
dispatches no new event, and the next tick tries again whatever happened before it. Five
minutes removes 80% of the starts and journal lines for about 2.5 minutes more offline
per lockout, which the Pi's current use does not notice. Fifteen minutes is three periods,
so one late or failed tick raises nothing.

## Rejected alternatives

| Option | Why not | Reopens if |
|---|---|---|
| **The minutely timer**, as shipped in #545 | 1,440 starts and ~4,300 journal lines a day to save ~2.5 min per lockout, six lockouts in the archive | an outage of a few minutes starts to matter, and the dispatcher hook below is still unconfirmed |
| **A NetworkManager dispatcher hook plus a 15-minute timer**: a root-owned script in `/etc/NetworkManager/dispatcher.d/` that runs `systemctl start --no-block pi-wifi.service` on `wlan0 down` | saves ~2.5 min per lockout over D2, for a second install path under `/etc`, a pinned sudoers line, a by-hand sudoers reinstall, and a hook whose key event — `down` on `activated -> need-auth -> failed` — nothing on this board has shown | an outage of a few minutes starts to matter (the Pi in daily use, reached remotely, with something time-critical on it), or lockouts become frequent enough that minutes add up; a log-only hook first confirms that `down` is dispatched |
| **A dispatcher hook alone**, no timer | a failed activation dispatches no new `down`, so a second attempt never comes; a `down` missed while the dispatcher or NetworkManager restarts leaves the board offline for good, the failure #545 removed | never |
| **The recoverer inside the dispatcher hook** | dispatcher scripts run as unconfined root, so the recoverer would lose D1's confinement | never |
| **A NetworkManager setting** instead of a recoverer | none clears a no-secrets block: `autoconnect-retries` and `auth-retries` do not touch it (#545) | a NetworkManager release documents one |
| **Stopping the rekey failure** with a host Wi-Fi setting | untested, and a recoverer is still needed for a lockout the setting misses; it is #764, worth one try on its own | #764 finds a setting that ends the lockouts, which may lengthen D2's period further |

## Consequences

- **Good:** 288 starts and ~860 journal lines a day instead of 1,440 and ~4,300, with a
  one-line change to the timer and one to `LIMITS`.
- **Good:** nothing new on the host: no file under `/etc`, no sudoers line, no hand step.
- **Good:** a recovery still cannot be missed, since every tick looks afresh.
- **Bad:** a lockout now costs 30 s plus up to five minutes offline, about three on
  average, instead of about 70 s.
- **Bad:** the sentinel reports a stopped `pi-wifi.timer` after 15 minutes instead of 5.
- **Bad:** whether NetworkManager dispatches `down` at a lockout stays unknown, so
  reopening the hook starts with a measurement.

## Confirmation

- D1: `deploy/systemd/pi-wifi.service`, its confinement held by
  `tests/test_install_script.py` and its lack of a `User=` by `tests/test_unit_users.py`;
  the mechanism by `tests/test_wifi_recover.py`. `docs/SECURITY.md` states it.
- D2: `OnCalendar=*:0/5` in `deploy/systemd/pi-wifi.timer`, and
  `LIMITS["pi-wifi.timer"]` in `src/home_platform/sentinel/timers.py`, held by
  `tests/test_sentinel_timers.py`. `docs/ARCHITECTURE.md`, `docs/SECURITY.md` and
  `docs/manual-steps/raspberry-pi-host.md` state the rate.

## Follow-ups

1. #766: start `pi-wifi` every five minutes, allow it fifteen in `LIMITS`, and say "every
   five minutes" wherever the docs say "every minute" for it (D2).

## Sources

Read on 2026-12-21.

- #545, *the Pi's Wi-Fi gives up for good after a failed rekey*, its grooming of
  2026-10-27, and PR 554, merged 2026-10-27.
- #580, *walk part 6 of 11 — the host services*,
  [Stage 1](https://github.com/MichaelWeinhold/home_monitoring/issues/580#issuecomment-7919648981),
  2026-12-21.
- #765, *What the archive shows* and *The options*, 2026-12-21.
