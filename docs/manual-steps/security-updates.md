# Security updates

**Decided in ADR 0012 D2 and applied on 2026-10-10 under #281.** The Pi installs Debian's
security updates by itself through the `apt-daily` timers; everything else is an attended
`apt upgrade`, whose steps are `.claude/skills/upgrading-the-pi/SKILL.md`. D2's three
conditions: the first catch-up is attended, `mosquitto` is blacklisted, and nothing reboots.

**State.**

- `unattended-upgrades 2.12` is installed. It wrote `/etc/apt/apt.conf.d/20auto-upgrades`
  itself, with `Update-Package-Lists "1"` and `Unattended-Upgrade "1"`.
- `/etc/apt/apt.conf.d/52home-monitoring` is `deploy/apt/52home-monitoring` byte for byte,
  `root:root 644`, `sha256 d4d36497`: two origins, `-security` and `-updates`, the
  `mosquitto` blacklist and `Automatic-Reboot "false"`. `#clear` empties the list Debian's `50unattended-upgrades` would add the point release to,
  and `52` sorts after `50`. The blacklist is a regular expression, so `libmosquitto1` and
  `mosquitto-clients` are held as well.
- The preflight's check 8 fails when the policy differs from its tracked file in the
  checkout.
- Most of what looks like security is not on this host: `wpasupplicant`, `openssh-server`,
  `libc6`, `sudo` and `systemd` come from the point release or the Raspberry Pi archive, so
  they move **only** through an attended upgrade.
- The kernel is `6.18.50+rpt-rpi-2712`; `6.12.62` and `6.12.47` stay installed as the
  rollback. `apt autoremove` is left alone, for the reason [*The boot target*](boot-target.md) gives.
- The last attended run, #490, owes no reboot. It left `tailscale 1.104.2` and
  `rpi-eeprom 28.34-1`, whose bootloader image did not move — `CURRENT` is still the
  release [*The bootloader EEPROM*](bootloader-eeprom.md) names.
- **A security release that needs a package new to the host is held back, by design.**
  The new package comes from `trixie` itself, which is not an allowed origin, so
  `unattended-upgrades.log` says `fails to be marked for upgrade` and `kept back` every day.
  The attended upgrade takes it, or the package comes off: LibreOffice did, under #787. →
  [*LibreOffice*](libreoffice.md).
- **18 packages are held back, 0 of them security**: the `libcamera`, `rpicam-apps` and
  `pipewire` cluster, which moves only if `libcamera0.6` is removed. `apt upgrade` will
  not take it, and taking it is its own decision. → ADR 0013, D3.

**Reproduce.** The operator's, in their own terminal, **near the board**: `wpasupplicant` is
among the packages on a Wi-Fi-only host. Take the attended catch-up first, then the policy,
then the package. Copy the policy to `~/52home-monitoring` from a named revision and compare
the `sha256` at both ends, as [*1. The sudoers allowlist*](ssh-and-sudo.md#1-the-sudoers-allowlist) does, then:

```bash
sudo apt update
sudo apt upgrade
apt-config --config-file ~/52home-monitoring dump | grep Origins-Pattern
sudo install -o root -g root -m 644 ~/52home-monitoring /etc/apt/apt.conf.d/52home-monitoring
rm ~/52home-monitoring
sudo apt install unattended-upgrades
```

⚠️ The policy before the package, or the package runs on Debian's defaults, the point release
included.

⚠️ Parse the copy before installing it: a file in `/etc/apt/apt.conf.d/` that does not
parse breaks every `apt` invocation on the host. That parse **layers** the copy on what is
installed, so a policy already in place shows `Package-Blacklist` twice, while
`Origins-Pattern` does not — `#clear` empties that list first.

⚠️ `apt upgrade` is not `apt-get upgrade`: it installs new packages, the kernel among them.
`apt-get -s full-upgrade` is the simulation that predicts it. Reboot attended afterwards.

**Verify** with the tool, not by reading `/etc`:

```bash
apt-config dump | grep -E "Origins-Pattern|Package-Blacklist|Automatic-Reboot |Periodic::(Update|Unattended)"
sudo unattended-upgrade --dry-run --debug 2>&1 | grep -E "Allowed origins|blacklist|Packages that will|No packages found"
```

One `Origins-Pattern` entry, `-security`; `Initial blacklist: mosquitto`;
`Automatic-Reboot "false"`; both `Periodic` values `"1"`. Then `check-broker`, and the
preflight, whose check 8 compares the installed policy with the checkout.

**Undo.** `sudo apt purge unattended-upgrades` (which takes `20auto-upgrades` with it), then
`sudo rm /etc/apt/apt.conf.d/52home-monitoring`.

## Widening the policy to `trixie-updates`

Decided in ADR 0013 D2, applied on 2026-10-12 at 11:55 under #306. The second origin in
**State** above is this: Debian's `-updates` suite, its channel for fixes too urgent to wait
for a point release. On this host it reaches neither the kernel nor the firmware, which are
Raspberry Pi's. The Raspberry Pi archive and Tailscale stay attended, and `mosquitto` stays
blacklisted — this is the widening that would otherwise newly expose it.

**Reproduce.** `deploy/apt/52home-monitoring` carries both origins, so installing it as
**Reproduce** above does is the widening. The operator's: `sudo install` into `/etc/apt` is
not in the allowlist.

**Verify.** `sudo unattended-upgrade --dry-run --debug` → `Allowed origins are:
origin=Debian,codename=trixie-security,label=Debian-Security,
origin=Debian,codename=trixie-updates,label=Debian` and `Initial blacklist: mosquitto`. A
third origin means `#clear` did not run.
**Undo.** Install a copy without the `-updates` line over it; nothing else has to be undone.
