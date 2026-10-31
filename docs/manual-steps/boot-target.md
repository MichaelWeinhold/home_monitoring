# The boot target

**Decided in ADR 0012 D4 group two, amended, and applied on 2026-10-09 under #285**, on the
operator's answer: nobody uses a screen on this Pi.

**State.** `/etc/systemd/system/default.target` → `/usr/lib/systemd/system/multi-user.target`.
The desktop is installed and never started; `lightdm.service` is `inactive` after a boot. The 67
desktop packages `apt-get -s autoremove` offers are **left installed**, on the operator's
decision: removing them is a large `apt` change to make on its own, package by package.

⚠️ The desktop was never on the critical path, so this does not shorten a wake: both targets
wait on `NetworkManager-wait-online.service`, the Wi-Fi association ([*The link this host is
on*](raspberry-pi-host.md#the-link-this-host-is-on)). A boot well under 15.5 s of userspace would reopen the measurement #285 asked for.

⚠️ `tty1` still logs `michi` in automatically
(`/etc/systemd/system/getty@tty1.service.d/autologin.conf`, `agetty --autologin michi`), so
anybody at the keyboard has a shell, though `sudo` still asks for the password. It is also the
fallback console [*The host firewall*](host-firewall.md) relies on. A physical-access question nobody has asked yet.

**Reproduce.** The operator's:

```bash
sudo systemctl set-default multi-user.target
```

It changes the next boot and stops nothing.

**Verify**, after the next boot: `systemctl get-default` reads `multi-user.target` and
`systemctl is-active lightdm.service` reads `inactive`.

**Undo.** `sudo systemctl set-default graphical.target`.

→ `docs/pi-history/boot-target.md` for the record.
