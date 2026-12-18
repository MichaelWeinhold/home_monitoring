# The boot target — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *The boot target*, under #349. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## The boot target

**Decided in ADR 0012 D4 group two, amended, and applied on 2026-10-09 under #285.** The
operator's answer, which is a statement about the household and cannot be read off the
host: **nobody uses a screen on this Pi.** So it boots `multi-user.target`, and the
desktop is installed but never started. `sudo systemctl set-default graphical.target`
puts it back at the next boot.

Run on the Pi as `michi`, in the operator's own terminal. `scripts/pi_preflight.py` was
**7/7** at 23:07 beforehand.

- [x] Read first, on the wake boot of 20:47:14 that the end-to-end sleep run measured
      (`docs/pi-history/raspberry-pi-host.md`) — still the running boot at 23:07, `/proc/uptime` `8409.76`:

      ```bash
      systemd-analyze
      systemd-analyze critical-chain graphical.target
      systemctl show -p ActiveEnterTimestampMonotonic lightdm.service ssh.service \
          multi-user.target graphical.target
      ```

      | Unit | Active at, monotonic |
      |---|---|
      | `ssh.service` | 8.216 s |
      | `lightdm.service` | 8.346 s |
      | `multi-user.target` | 17.411 s |
      | `graphical.target` | 17.411 s |

      ⚠️ **The desktop is not on the critical path, so this change does not shorten a wake.**
      `multi-user.target` and `graphical.target` are reached in the same instant, and what
      both wait for is `home-monitoring.target` → `network-online.target` →
      `NetworkManager-wait-online.service` at **+7.033 s**, the longest unit in
      `systemd-analyze blame` — the Wi-Fi association, *The link this host is on* above.
      `lightdm` was up nine seconds before either target.

      ⚠️ **That boot did not have the briefing agent stopped**, though ADR 0012 D4 said so.
      It was stopped from the UI at 20:20:13 on the boot before; it is `enabled`, so
      `journalctl -u briefing-agent.service -b` shows it starting at 20:47:29 and ready at
      20:47:31 on this one.

      So the before/after wake-boot pair #285 asked for was **not taken**, on the operator's
      decision: the reading above predicts no difference, and the pair costs a sleep cycle.
      What would reopen it is the next boot's `systemd-analyze` putting `multi-user.target`
      materially earlier than 15.5 s of userspace.

- [x] Switch the default, which is the whole change:

      ```bash
      sudo systemctl set-default multi-user.target
      systemctl get-default
      ```

      ```
      Removed '/etc/systemd/system/default.target'.
      Created symlink '/etc/systemd/system/default.target' → '/usr/lib/systemd/system/multi-user.target'.
      multi-user.target
      ```

      At 23:33 `readlink /etc/systemd/system/default.target` read
      `/usr/lib/systemd/system/multi-user.target` and the preflight was **7/7**. `lightdm`
      is still `active`: `set-default` changes the next boot and stops nothing, and nobody
      ran `systemctl stop lightdm.service`, so the desktop runs until the Pi next boots.

- [x] At the next boot, for whatever reason it happens, read `systemctl get-default`,
      `systemctl is-active lightdm.service` (expect `inactive`) and `systemd-analyze`, and
      write the figures here beside the table above.

      The next boot was the attended reboot onto the 6.18.50 kernel at 00:27 on 2026-10-10,
      under *Security updates*. `get-default` read `multi-user.target` and `lightdm.service`
      read `inactive`. `systemd-analyze` read
      `Startup finished in 1.714s (kernel) + 14.426s (userspace) = 16.140s` and
      `multi-user.target reached after 14.354s in userspace`; `ssh.service` was active at
      8.176 s. That is 14.4 s of userspace against the 15.5 s that would reopen the
      before/after pair. It was not a wake boot and it ran a different kernel, so it is
      consistent with the prediction rather than a measurement of the desktop's cost.

⚠️ **Not changed, and found on the way: `michi` is logged in automatically on the console.**
`/etc/systemd/system/getty@tty1.service.d/autologin.conf` runs
`agetty --autologin michi`, and `/etc/lightdm/lightdm.conf` sets `autologin-user=michi`
with `autologin-session=rpd-labwc`. Booting headless ends the second; the first stays, so
anybody at the keyboard has a shell as `michi`. `sudo` still asks for the password. That is
a physical-access question and nobody has asked it yet.

**The 67 desktop packages `apt-get -s autoremove` offers are left installed**, on the
operator's decision. Nothing starts them on `multi-user.target`, and removing them is a large
`apt` change best made on its own, read package by package — never as a blanket
`autoremove`.

## Moved under #548, 2026-10-27

Verbatim from `docs/MANUAL_STEPS.md`, *The boot target*, as it stood at `5b15f19`.

on*). Measured at 14.4 s of userspace afterwards against 15.5 s before; a boot well under that
would reopen the before/after measurement #285 asked for.
