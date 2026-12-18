# When the Pi went silent, 2026-10-09

Moved verbatim from `docs/MANUAL_STEPS.md`, a subsection of *Raspberry Pi host*, under #348. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

### When the Pi went silent, 2026-10-09

Kept because ADR 0004 D2 wants the Pi's state derivable from `production` plus this file, and
because it changed two things: how the sleep test above decides whether a wake worked, and what
a failed `install.sh` can mean here.

**What happened, in CEST.** The board was down overnight from about 01:14, booted at about
09:47:37, was healthy at 10:07 with `restarts=0`, and **stopped answering at about 10:21**. It
was powered and its LED was green throughout. It came back at about 10:40:08.

**It was not a halt and not an address change.** `arp -an` had `192.168.178.25 at (incomplete)`
and `ndp -an` had its global IPv6 `(incomplete)`, so nothing on the segment held either
address — a DHCP lease change would have left the IPv6 SLAAC address answering, and it did not.
`tailscale status` from the laptop read `rasperypi5 … offline, last seen 10m ago`, which
Tailscale learns from the Pi's **own outbound** connection to its coordination server and which
never touches the local network. So the board had lost *all* networking, not merely LAN
reachability. Nothing had been deployed at that point: `pi-sleep.service` and `pi-sleep.timer`
both read `not-found`, no schedule file existed, and `install.sh` had never run — so no code in
this repository could have powered it off or closed a port.

**Probable cause, and why it stays probable.** The only path is `wlan0`, which was reading
**-71 dBm** and **-81 dBm** that morning with retry discards already accumulating.
→ *The link this host is on*, above. The current boot's kernel log carries **no** undervoltage,
no throttling, no I/O error, no hung task, no OOM and no hardware error — the four warnings
present are ordinary Pi 5 boot noise — so a failing PSU or SD card is not supported. A
`brcmfmac` dropout on a marginal link fits every symptom. It cannot be proven, because the
previous boot's journal is gone: `journalctl --list-boots` lists **one** boot under
`Storage=volatile`.

⚠️ **`journal-archive.service` would not have caught this either.** It archives on an
*orderly* shutdown through `ExecStop=`, and a wedge followed by a power cut has no orderly
shutdown. The incident that most needed a record is in the class that fix misses.
→ `docs/adr/0011-journal-archive-at-shutdown.md`.

**The pre-NTP clock skew was observed again, and it is exactly what ADR 0008 D8 guards.** On the
10:40:08 boot, `briefing-agent` and `platform-ui` both recorded
`ExecMainStartTimestamp=10:31:40` at `ExecMainStartTimestampMonotonic=14.5 s` — a wall clock
**8.5 minutes earlier than the boot itself**, because systemd advances the clock to the previous
anchor before NTP corrects it. Read `ExecMainStartTimestampMonotonic` against `/proc/uptime`,
never the wall-clock value, exactly as ADR 0010 D2 says. A minutely enactor tick inside that
window would have evaluated the schedule against 10:31 instead of 10:40, which is why the clock
gate exists and why it must never gain a plausible-clock fallback.

**The first `install.sh` failed on it, and the second succeeded.** Both units are `Type=notify`
since #248, so the agent sends `READY=1` only once Telegram answers. On the first run it did
not:

```
{"error": "ConnectError: [Errno -3] Temporary failure in name resolution", "event": "poll failed"}
{"error": "ConnectError", "event": "telegram did not answer, so the agent is not ready"}
```

`install.sh` stopped at `restart briefing-agent.service`, after every unit file was installed
and the target started but **before** `platform-ui.service` was restarted — so the Pi sat with
new unit files and one old running process. `Restart=on-failure` recovered the agent by itself
on the next attempt (`restart counter is at 1`), and a re-run of `install.sh` with DNS working
completed and reported all five units installed and running, with `NRestarts=0` and
`Result=success` on every one.

⚠️ **So on this host a deploy now depends on name resolution and on Telegram answering.** That
is `Type=notify` working as designed — a unit that cannot reach its conversation adapter is not
ready — but on a `-81 dBm` link it makes `install.sh` fail for reasons that have nothing to do
with the release. Re-running it is the first thing to try, and it is safe: the script is
idempotent. Rolling `production` back, which is what a failed install normally calls for, would
have been the wrong response here.

**Two operator power cycles later the same day, so the archive is accounted for.** Neither was
a fault. The **11:28:15** reboot was `sudo` at the keyboard — `sudo[6019]: session opened for
user root(uid=0) by michi(uid=1000)`, then `systemd-logind[728]: The system will reboot now!` —
and the **11:58:50** power-off was the power key, logged `Power key pressed short` twice and
`The system will power off now!`. The board stayed off until **20:02:26**. Both shutdowns were
orderly, so `journal-archive.service` captured both boots: `/var/lib/home-platform-journal`
holds `0a80…bec0` (10:31:30 → 11:28:16) and `30be…d033` (11:28:45 → 11:58:50), 8 MB each,
owned `root:systemd-journal` at `2750`, and `journalctl --directory=… --list-boots` reads
either as the operator. `/var/log/journal` is still empty. `journal-archive check-config` in
the production profile reported `archived 2 boots, 16777216 bytes` with retention
`14 boots, 256 MB`. That is four of the readings the archive item under *journald settings for
the log views* asks for, on two boots rather than one; its box stays open for the one left —
the Logs page's own count, which needs somebody to look at the UI.

⚠️ **The 20:02 boot showed the skew again, and by eight hours this time.** On the live boot
`journalctl --list-boots` reports a first entry of **11:58:54** — the anchor in
`/var/lib/systemd/timesync/clock`, which is where the previous boot stopped — while
`/proc/uptime` read `156.92` at `20:05:03`, so the kernel started at **20:02:26**. `date` minus
`/proc/uptime` was right, and every wall clock from the first seconds of that boot was wrong by
8 h 3 min. By 20:05 `timedatectl` read `System clock synchronized: yes`, and `pi-sleep.service`
recorded `ExecMainStartTimestamp=20:05:00` against
`ExecMainStartTimestampMonotonic=153.7 s`, which agrees with the uptime arithmetic. Read the
monotonic value, as ADR 0010 D2 says.
