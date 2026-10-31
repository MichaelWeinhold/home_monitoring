# Cockpit

Not installed, decided on 2026-10-06 under #64. The seven `cockpit` packages are purged,
`/etc/cockpit`, which `apt` does not take and which held a private key, was removed by hand,
and nothing listens on 9090. `sudo apt install cockpit` restores it, if ADR 0005's reopen
condition is ever met.

⚠️ Read `sudo apt-get -s autoremove` before any autoremove and purge **by name**, never by a
glob such as `cockpit*`. `libwlroots-0.18`, an orphan of a `labwc` upgrade, is left installed on
purpose: removing something else is not the operation that should decide the desktop stack.

→ `docs/pi-history/cockpit.md` for the record.
