# ModemManager, cups-browsed and bluetooth

**Decided in ADR 0012 D4, group one, and applied on 2026-10-09 under #283.**

**State.** Not installed: `modemmanager`, `cups-browsed`, `bluez` and
`pulseaudio-module-bluetooth`, and the seven `libmbim`/`libqmi`/`libqrtr` libraries
`ModemManager` left behind. `/etc/bluetooth`, `/var/lib/bluetooth`, `/etc/ModemManager` and
`/etc/cups/cups-browsed.conf` are gone. `bluez-firmware` stays; it is files only. `cups` and
`avahi-daemon` stay `enabled active`, and **`avahi-daemon` is load-bearing**:
`rasperypi5.local` is mDNS.

**Reproduce.** The operator's. Stop before removing, then purge by name:

```bash
sudo systemctl disable --now ModemManager.service cups-browsed.service bluetooth.service
sudo apt purge modemmanager cups-browsed bluez pulseaudio-module-bluetooth
sudo apt-get -s autoremove
sudo apt purge libmbim-glib4 libmbim-proxy libmbim-utils libqmi-glib5 \
    libqmi-proxy libqmi-utils libqrtr-glib0
```

⚠️ Read `apt-get -s remove --purge` first: it must name the four and not `cups` or
`avahi-daemon`. Read `-s autoremove` and purge by name: it also offers `libwlroots-0.18`, which
stays, for the reason [*Cockpit*](cockpit.md) gives.

**Verify.** `systemctl is-active` reads `not-found` for the three and `active` for `cups` and
`avahi-daemon`; `ss -tulnH` gains and loses no row; the preflight is **7/7**.

**Undo.** `sudo apt install modemmanager cups-browsed bluez pulseaudio-module-bluetooth`.

→ `docs/pi-history/modemmanager-cups-browsed-bluetooth.md` for the record.
