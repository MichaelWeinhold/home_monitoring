# Raspberry Pi host — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *Raspberry Pi host*, under #348. → ADR 0016 D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## Raspberry Pi host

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
