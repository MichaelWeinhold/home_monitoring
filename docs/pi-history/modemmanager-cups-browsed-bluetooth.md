# ModemManager, cups-browsed and bluetooth — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *ModemManager, cups-browsed and bluetooth*, under #349. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## ModemManager, cups-browsed and bluetooth

**Decided in ADR 0012 D4, group one, and applied on 2026-10-09 under #283.** All three
came with the Raspberry Pi OS desktop image, and nothing was using any of them: there is no
`ttyUSB*` device for `ModemManager` to manage, `cups-browsed` is network printer discovery
and the component behind the 2024 remote-code-execution chain, and adapter `hci0` exists but
nothing in this repository has ever used Bluetooth. `sudo apt install modemmanager
cups-browsed bluez pulseaudio-module-bluetooth` puts all four packages back.

⚠️ **Not in this section:** `cups`, `avahi-daemon` and `lightdm` with `graphical.target`
are D4's group two, and they are the operator's question. **`avahi-daemon` stays** either
way — `rasperypi5.local` is mDNS. The desktop was answered under #285 → *The boot target*.

Run on the Pi as `michi`, in the operator's own terminal — `sudo` needs a password since
*SSH and sudo on the Pi*. `scripts/pi_preflight.py` was **7/7** at 21:32 beforehand.

- [x] Read first. All three units were `enabled active`, `ls /dev/ttyUSB*` found nothing,
      and the dry run named exactly four packages, with `cups` and `avahi-daemon` not among
      them:

      ```bash
      apt-get -s remove --purge modemmanager cups-browsed bluez
      ```

      `pulseaudio-module-bluetooth` is the fourth, pulled in because it depends on `bluez`.
      The dry run also listed `libmbim-glib4`, `libmbim-proxy`, `libmbim-utils`,
      `libqmi-glib5`, `libqmi-proxy`, `libqmi-utils`, `libqrtr-glib0` and
      `libwlroots-0.18` as no longer required.

- [x] Stop and disable the three first, so nothing half-removed is left running:

      ```bash
      sudo systemctl disable --now ModemManager.service cups-browsed.service bluetooth.service
      ```

      It removed `bluetooth.target.wants/bluetooth.service`, `dbus-org.bluez.service`,
      `dbus-org.freedesktop.ModemManager1.service`, and the `multi-user.target.wants`
      links for `cups-browsed.service` and `ModemManager.service`.

- [x] Purge the four **by name**:

      ```bash
      sudo apt purge modemmanager cups-browsed bluez pulseaudio-module-bluetooth
      ```

      `Removing: 4`, 13.9 MB freed, and config files purged for `cups-browsed`, `bluez` and
      `modemmanager`.

- [x] ⚠️ Read `autoremove` with `-s` first, then purge the orphans **by name** — the
      *Cockpit* precedent above:

      ```bash
      sudo apt-get -s autoremove
      sudo apt purge libmbim-glib4 libmbim-proxy libmbim-utils libqmi-glib5 \
          libqmi-proxy libqmi-utils libqrtr-glib0
      ```

      `-s autoremove` offered eight: the seven `ModemManager` libraries and
      `libwlroots-0.18`. The seven were purged (`Removing: 7`, 7,419 kB freed).
      ⚠️ `libwlroots-0.18` was **left installed**, for the reason the *Cockpit* section gives,
      and is still queued. `bluez-firmware` also stays installed — it is firmware files
      only, with no unit.

- [x] Confirm it, which is #283's *Done when*. Read at 21:35, from the laptop:

      ```bash
      ssh rp5 'systemctl is-active ModemManager.service cups-browsed.service bluetooth.service cups.service avahi-daemon.service'
      ssh rp5 'ss -tulnH'
      HOME_MONITORING_PI_HOST=rp5 HOME_MONITORING_PI_ROOT=/srv/home_monitoring \
          uv run python scripts/pi_preflight.py
      ```

      The three are `not-found`, and `cups` and `avahi-daemon` are `enabled active`.
      `ss -tulnH` is **row-for-row identical** to the reading at
      21:32: it gained no row and lost none, `cups` is still on `127.0.0.1:631` and
      `[::1]:631`, and `avahi-daemon` is still on `5353/udp`. `/etc/bluetooth`,
      `/var/lib/bluetooth`, `/etc/ModemManager` and `/etc/cups/cups-browsed.conf` are gone.
      The preflight is **7/7** again, so mDNS and `ssh rp5` were untouched.
