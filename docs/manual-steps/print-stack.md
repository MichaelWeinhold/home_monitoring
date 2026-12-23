# The print stack

**Decided by the operator on 2026-12-23 and applied the same day under #875**, by ADR 0012
D4 group two: nobody prints from this Pi, and nobody plans to. `cupsd` ran as root behind
`127.0.0.1:631` and `[::1]:631` with nothing to do.

**State.** Not installed: the 18 packages the table below marks as going. `cups.service`,
`cups.socket` and `cups.path` are gone, and nothing listens on `631`. `/etc/cups` holds only
`subscriptions.conf` and `subscriptions.conf.O`, which `cupsd` wrote and no package owns.
`/usr/share/hplip/data/models/models.dat` is `libsane-hpaio`'s, which stays.

**What goes, and what stays.**

| Package | Goes or stays | Why |
|---|---|---|
| `cups`, `cups-daemon`, `cups-core-drivers`, `cups-server-common` | goes | the daemon behind `:631`, and what only it reads |
| `cups-client`, `cups-common`, `cups-ipp-utils`, `cups-ppdc` | goes | the `lp` commands and tools; nothing else on the host depends on them |
| `cups-filters`, `cups-filters-core-drivers` | goes | the filters `cupsd` runs a job through |
| `printer-driver-escpr`, `printer-driver-hpcups`, `printer-driver-postscript-hp`, `hplip`, `hplip-data` | goes | the drivers, Epson's and HP's |
| `cups-pk-helper` | goes | the polkit helper that lets the desktop configure `cupsd` |
| `ipp-usb` | goes | the daemon udev starts when a USB printer is plugged in |
| `system-config-printer-udev` | goes | the udev hook that sets up a USB printer in `cupsd` |
| `libcups2t64` | stays | GTK 2, 3 and 4, Qt 5 and OpenJDK link against it |
| `ghostscript` | stays | files only, no daemon |
| `system-config-printer-common`, `python3-cups`, `python3-cupshelpers` | stays | files only; purging them takes `rpinters`, which the desktop metapackage `rpd-preferences` recommends, and the desktop is out of scope |

The libraries the 18 alone used — `libcupsfilters1t64`, `libcupsimage2t64`, `libhpmud0`,
`libsane-hpaio` and others — stay as autoremovable, because `apt autoremove` is left
alone, for the reason [*The boot target*](boot-target.md) gives.

**Reproduce.** The operator's. Simulate first, then stop the units and purge the same 18
by name:

```bash
apt-get -s remove --purge \
  cups cups-daemon cups-core-drivers \
  cups-server-common cups-client \
  cups-common cups-ipp-utils cups-ppdc \
  cups-filters cups-filters-core-drivers \
  printer-driver-escpr printer-driver-hpcups \
  printer-driver-postscript-hp hplip \
  hplip-data cups-pk-helper ipp-usb \
  system-config-printer-udev | grep 'to remove'
sudo systemctl disable --now \
  cups.path cups.socket cups.service
sudo apt purge \
  cups cups-daemon cups-core-drivers \
  cups-server-common cups-client \
  cups-common cups-ipp-utils cups-ppdc \
  cups-filters cups-filters-core-drivers \
  printer-driver-escpr printer-driver-hpcups \
  printer-driver-postscript-hp hplip \
  hplip-data cups-pk-helper ipp-usb \
  system-config-printer-udev
```

⚠️ The simulation must read `0 upgraded, 0 newly installed, 18 to remove`. Any other count
means it caught a package outside the print stack: purge nothing and list it. Without
`--autoremove`: with it, the purge takes 283 packages, the desktop and the old kernels
among them.

**Verify.**

```bash
systemctl is-active cups.service cups.socket cups.path
ss -tulnH | grep -c :631
dpkg -l | grep -cE '^ii +(cups|hplip|ipp-usb|printer-driver|system-config-printer-udev)'
```

The first reads `inactive` three times, the other two `0`, and the preflight is **8/8**.

**Undo.** `sudo apt install` with the same 18 names, which enables the three units again.
