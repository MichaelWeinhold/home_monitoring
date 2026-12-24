# The sentinel's sudoers entries and its first alert

**State.** The seven lines are in the block under [*SSH and sudo on the Pi*](ssh-and-sudo.md), where they are
state: the unit install into `/etc/systemd/system/platform-sentinel.service` plus the six
verbs `enable`, `reenable`, `disable`, `start`, `stop`, `restart`, each pinned to
`platform-sentinel.service` by name. The unit itself is installed by `install.sh`, so
nothing here is hand-made any more. The alert path is proven end to end: one
`logger -p user.crit` line produced one Telegram message, the identical line ten minutes
later produced none, and `— 1 more` followed when the fifteen-minute window closed.

⚠️ **Until the config page writes `notification-rules.json`, every rule is on at
`CRITICAL`** — a first deploy alerts with nothing configured. The file is the config
page's and needs no hand edit.

⚠️ **The only thing this host has ever logged at `0..2` is `sudo: a password is
required`** — ADR 0018's allowlist refusing a command, five times in the fifteen days to
2026-10-24 and no hardware or kernel fault at all, so an arriving alert is likelier to be a
session reaching past the allowlist than a Pi in trouble. It **does** collapse on a repeat
from a second login since #422: the collapse key masks the digits in the unit as well, so a
per-login `session-8.scope` and `session-24.scope` are one fault. → #360, #422.

**Verify.** `logger -p user.crit "sentinel test"` → one message titled
`kernel: sentinel test`, `kernel` because `logger` writes with no unit. A repeat of the
same line inside fifteen minutes is collapsed and **logs nothing**, so confirm it from
`journalctl -p crit`, never from the chat it did not reach.

**A rules change is picked up without a restart**: a save on `/settings/notifications` is
logged as `the notification rules changed, so the watch restarts`, and the unit runs on.

⚠️ **`restarts` is switched off on this host, deliberately. Do not switch it back on.**
The file did not exist when #449 was promoted, so every rule defaulted on and the
demonstration below alerted with nothing configured; the operator's own save that
afternoon created it with `log_level` alone. Off is the state the operator chose.

⚠️ **`timers` reads off after the promotion that carries #451**, because the saved file
lists `log_level` alone. Switching it on is the operator's choice, as `restarts` was.

- [ ] **Watch a stopped timer become one alert, after the promotion that carries #451,
      with `timers` on.** `sudo systemctl stop pi-wifi.timer`, wait a minute for exactly one
      `pi-wifi.timer is stopped`, then `sudo systemctl start pi-wifi.timer`. Both verbs
      are in the allowlist. Record it in the issue.

⚠️ **`boot_unexpected` (#483), `storage_forecast` (#462), `boot_power_loss` (#725),
`sensor_threshold` and `sensor_contact` (#827) read off after their promotions**, for the
same reason: the saved file lists `log_level` alone. Each is the operator's to switch.
`boot_power_loss` starts off everywhere, since the operator at the wall is its usual cause,
and `sensor_contact` too, so a door does not page the operator.

- [ ] **See one power-loss alert, after the promotion that carries #725, with
      `boot_power_loss` on.** Pull the Pi's power while it runs, restore it, and expect within
      a minute or so exactly one `The Pi came back from a power loss` that says
      `It was off for at most …`; then `sudo systemctl restart platform-sentinel.service` and
      expect nothing more. Record it in the issue.

**The watchdog works on this host**: a frozen `platform-ui` is killed inside its
`WatchdogSec=` and restarted, and that raises one `… restarted on its own`. → #449.

**Verify.** The operator types the freeze — the process is `platform-ui`'s and the verb is in
no allowlist, and a session's refused attempt is itself an alert:

```bash
sudo systemctl kill -s STOP --kill-whom=main platform-ui.service
```

`journalctl -u platform-ui.service` then shows `Watchdog timeout` between half and the
whole of `WatchdogSec=` later, and `NRestarts` reads one higher.
