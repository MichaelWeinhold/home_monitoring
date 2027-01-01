# Raspberry Pi host

**State.**

- The deployment checkout is **`/srv/home_monitoring`**, `michi:home-platform 750`, on
  `production`, cloned from this repository. It holds the real `config.toml`, gitignored. `HOME_MONITORING_PI_ROOT` names it. It is deliberately **not** under a home
  directory: `/home/michi` is `drwx------`, and a checkout below it is a unit that enables
  cleanly and never starts. → #86, ADR 0004 D3.
- **`install.sh` provisions the rest** (#95): the unit users, the checkout's group
  `home-platform`, `config.toml` group-readable, the journal archive directory, and the
  interpreter under `/opt/uv/python`. A unit that keeps state has its
  `StateDirectory=` make `/var/lib/<unit>` at start; `pi-wifi` and `platform-notifier` keep
  none. It never widens a home
  directory: given a checkout it cannot let the service account into, it names the directory
  and stops.
- `uv` 0.10.8 for `michi`, at `/home/michi/.local/bin/uv`.
- `/etc/credstore` still holds `agent.token-encryption-key`, generated with `openssl rand
  -base64 32` and never displayed. No unit loads it since #964, and a rebuild skips it.
- `config.toml` has `latitude`/`longitude` at Munich, `48.1372, 11.5756`, by the operator's
  choice (#303). Real home coordinates stay out of every tracked file.
- The timezone is `Europe/Berlin` (`timedatectl`), matching `[briefing.general] timezone`, and the RTC
  runs UTC, which is what ADR 0008 D3 writes the wake alarm against.

**Reproduce**, the two things a script cannot do — put the code and a credential on the machine:

```bash
sudo install -d -o michi -g michi /srv/home_monitoring
git clone -b production <this repository> /srv/home_monitoring
```

Then write `config.toml` and the credstore → *Setting a credential*, and run `install.sh`.

⚠️ `uv` is **not** on the `PATH` a non-interactive `ssh` command gets: use the absolute path the
preflight prints. `install.sh` needs it; the running units do not.

⚠️ `UV_PYTHON_INSTALL_DIR=/opt/uv/python` is not cosmetic: the project pins 3.12, Debian 13
ships 3.13, and `uv`'s default under `~/.local/share/uv/` is unreachable for the service
account — `203/EXEC` at the next restart (#107).

⚠️ One checkout on the Pi, never two: a second is exactly what ADR 0004 D4 refuses to let a
default guess at.

- [ ] Fit the official RTC backup cell and set `dtparam=rtc_bbat_vchg=3000000` in
      `/boot/firmware/config.txt`. No cell today (`/sys/class/power_supply/` is empty). ADR 0008
      needs it only for a schedule to survive a **mains cut**, not the wake. → *Halt and RTC wake*.

⚠️ The next three boxes go in the deploy sitting of the promotion that carries them, once the
checkout is on it and before `install.sh`, in #958's order: `production`'s `briefing-agent`
refuses a table it does not know, so none of them goes in earlier.

- [ ] For #819, add `[addons]` with `enabled = ["briefing", "giveaways"]` to `config.toml`;
      it holds `[giveaways]` → [*The giveaways add-on*](../../addons/giveaways/MANUAL_STEPS.md).
      `install.sh` refuses a table no enabled add-on owns. Check: `uv run python -m
      home_platform --config config.toml check-config` names every table's owner and exits
      `0`. → ADR 0040, D7.
- [ ] For #820, add `[sleep]` with `awake_at = ["<send_at>"]` to `config.toml`, the value
      copied from `[briefing] send_at`. `install.sh` refuses while the briefing's send time
      is not in it. Check: `uv run briefing-agent --config config.toml check-config` prints
      `in [sleep] awake_at` and exits `0`. → ADR 0040, D8.
- [ ] For #827, add `[readings]` and its `[[readings.threshold]]` tables to `config.toml`,
      copied from `config.example.toml`; without them the unit raises a door contact alone.
      The broker account `readings` is in place. Check: `check-broker` with
      `N=platform-readings` passes, and `uv run platform-readings --config config.toml check-config` lists each
      threshold and exits `0`. → ADR 0040, D10.

## Setting a credential

**State.** Every secret is a file in `/etc/credstore`, `root:root 0700`, named for its store,
`0600`, handed to a unit by its `LoadCredential=` lines. No `.env` is read in production; what
is not secret — `[briefing]` and its tables, `[broker]`, `[notifier]` and its channel
tables — is in `config.toml`. → ADR 0024.
`.venv/bin/python -m home_platform.secrets required` lists the stores no deploy starts without;
a unit's `check-config` names all of its own. An optional one left absent is read as unset.

**Reproduce**, a store at a time; `sudo -v` first, and read the length, never the value:

```bash
sudo -v
sudo install -d -m 700 /etc/credstore
S=agent.telegram-bot-token
systemd-ask-password -n "$S:" | sudo tee /etc/credstore/$S >/dev/null
sudo chmod 600 /etc/credstore/$S
sudo wc -c /etc/credstore/$S
```

**Verify.** `install.sh`: a unit missing a required store exits before it reports ready, so
the install's restarts fail. `NRestarts=0` on each after. A store that did not reach its unit
is named in `journalctl -u <unit>` as `Couldn't read inherited credential '<store>'`.

Nine stores are in place since 2026-12-25: three Telegram and encryption ones and the six
`<owner>.mqtt-password`, `readings` the last under #827; there is no `[broker]`, and no `.env` on the Pi.
`config.toml` carries `[telegram] chat_id`, `[notifier] channels`, `[notifier.telegram]
chat_id` and `[llm.terms] "gemini" = "paid"`; `~/config.toml.before-751` is the copy for a
rollback past #751, `~/config.toml.before-497` the one past #497.
→ #544, the promotion of `556d773` on 2026-10-27; the promotion of `09462b3` on 2026-12-21.

## Halt and RTC wake

ADR 0008 was accepted on what this host does across a halt.

**State.**

- **The RTC has no backup cell**, so it stops counting across a mains cut: it came up at
  `1970-01-01T00:00:14` after one on 2026-10-06 — and that line is what `POWER_LOSS` rests on,
  so the open box above, still the fix, turns nine of ADR 0022's fourteen boots `UNEXPLAINED`.
- **With the PSU live, a halt keeps the RTC's time and the alarm wakes the board.** By hand on
  2026-10-07, and by `pi-sleep.timer` itself on 2026-10-09, the kernel started about 14 s after
  the alarm epoch, and the alarm cleared itself.
- **`pi-sleep.service` ticks every minute**, as a resident loop. With no
  `/var/lib/platform-ui/sleep-schedule.json` the host never sleeps (ADR 0008 D6). The
  panel at `/settings/power` writes that file; no deploy writes or clears it.
- **`pi-sleep.timer` is gone.** The operator disabled it, removed its unit file and
  reloaded systemd at the keyboard on 2026-12-22, after the promotion of `c6e2c60`; no
  deploy installs it and no sudoers verb names it. `systemctl list-timers --all | grep
  pi-sleep` prints nothing. → ADR 0008 D2, #797, #805.

⚠️ `halt` is in no allowlist. Arming the alarm by hand is interactive `sudo` at the keyboard,
never `sudo -n`, and a board that does not wake needs the power button. → ADR 0008 D9.

⚠️ The clock is not reported synchronised for about the first 51 s of a boot, and the enactor
holds off until it is. → ADR 0008 D8.

⚠️ `install.sh` runs `pi-sleep check-config` as the operator, who cannot read the schedule, so
it prints `window      unknown — … [Errno 13] Permission denied` and exits `0`. Never widen the
file's mode or put the operator in group `platform-ui` to quiet it. To see the window, run
`sudo .venv/bin/pi-sleep --config config.toml check-config` at the keyboard. → ADR 0008 D10.

**Verify** after any change to the enactor, its unit or the host's boot path:
`.claude/skills/using-the-raspberry-pi/SKILL.md`, *The end-to-end sleep test*.

## The link this host is on

- **Wi-Fi only.** Ethernet is not permitted on this network, so `eth0` stays `DOWN` with
  `carrier=0`, and no cable changes that.
- **`wlan0` is on 5 GHz with a thin margin**: −71 to −83 dBm on 2026-10-09, `power_save` on,
  and it drops its own association. Anything that has to know whether the board is alive
  reads the disk, not the network.
- **The Wi-Fi firmware does not roam on its own.** `/etc/modprobe.d/brcmfmac.conf` holds
  `options brcmfmac roamoff=1`, written by hand on 2026-12-21. After a boot the operator
  types `sudo cat /sys/module/brcmfmac/parameters/roamoff` and reads `1`; an agent does not,
  since the parameter is `0400` root and no allowlist entry reads it. Delete the file and
  reboot to revert it. → ADR 0037, #764.

  ```bash
  echo 'options brcmfmac roamoff=1' | sudo tee /etc/modprobe.d/brcmfmac.conf
  sudo systemctl reboot
  ```

- **`pi-wifi.timer` re-activates, every five minutes, a Wi-Fi NetworkManager gave up on.** A
  failed handshake ends in `failed (no-secrets)` with autoconnect blocked for good; a `wifi`
  device still `disconnected` after 30 s gets `nmcli connection up`, and the journal says
  `activated again`. → #545, ADR 0036.

⚠️ Early in a boot the wall clock is the previous boot's anchor until NTP corrects it, by
eight hours once here. Read `ExecMainStartTimestampMonotonic` against `/proc/uptime`, never
the wall-clock start time. → ADR 0008 D8, ADR 0010 D2.
