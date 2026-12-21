# 37. The Wi-Fi firmware does not roam on its own; the supplicant roams

- **Status:** Proposed
- **Date:** 2026-12-21
- **Issue:** #764

In the context of a Pi whose Wi-Fi locks itself out with `failed (no-secrets)` and needs
`pi-wifi` to come back, facing nine lockouts that are all one event — the Broadcom firmware
roaming by itself from 2.4 to 5 GHz on the access point's steering request, against bands
that advertise different security — we decided for `brcmfmac roamoff=1`, so that only
wpa_supplicant roams, and against a NetworkManager band, BSSID, PMF or power-save setting,
to achieve a link that does not lock out at all, accepting one host file outside the
deploy path and a reboot to apply it.

## Context

- **Every lockout is a firmware roam from `…57:e8` (2.4 GHz) to `…57:e9` (5 GHz).** Each
  of the nine follows `WNM: Preferred List Available`, an 802.11v BSS transition request,
  then `Associated with …e9` with no `Trying to associate` before it, 0–8 s after a
  supplicant association on 2.4 GHz. Read on 2026-12-21 from the 14 archived boots, in
  #764.
- **The handshake fails on a security element from the other band.** Every time:
  `IE in 3/4 msg does not match with IE in Beacon/ProbeResp`. The AP's element is PSK +
  SAE with MFP capable; the one the supplicant compared against is PSK only, the element
  `…e8` advertises. `nmcli dev wifi list`: `…e9` is `WPA2 WPA3`, `…e8` is `WPA2`. Read
  the same day.
- **brcmfmac reports a firmware roam without the new BSS's security element**, so the
  supplicant has none of its own to check against (linux-wireless, *Getting IEs from
  CMD_ROAM*, 2021).
- **The firmware roams are exactly the lockouts.** Over the 14 boots: 48 transition
  requests, 9 firmware associations, 9 lockouts; about 590 associations the supplicant
  made itself, across both bands, none of which failed. Read the same day.
- **No rekey is involved**, although #545 and ADR 0036 call it one: no group rekey falls
  in the 15 s before any lockout.
- **Nothing on the host sets a `brcmfmac` option**: `/etc/modprobe.d/` holds
  `blacklist-8192cu.conf`, `raspi-blacklist.conf` and `rfkill_default.conf`. Kernel
  `6.18.50+rpt-rpi-2712`, firmware BCM4345/6 `7.45.265`, wpa_supplicant 2.10,
  NetworkManager 1.52.1. Read the same day.
- **5 GHz alone is thin here**: −71 to −83 dBm on 2026-10-09, 39 % on 2026-12-21
  (`docs/manual-steps/raspberry-pi-host.md`, *The link this host is on*).

## Decision

### D1 — `brcmfmac` loads with `roamoff=1`, so wpa_supplicant is the only roamer

`/etc/modprobe.d/brcmfmac.conf` holds `options brcmfmac roamoff=1`, and
`/sys/module/brcmfmac/parameters/roamoff` reads `1` after a boot.

A transition request then reaches only wpa_supplicant, which roams with a fresh scan of the
target and checks the handshake against that BSS's own element. That is the path the
archive shows working about 590 times without one failure.

### D2 — `pi-wifi` stays as ADR 0036 decides it

`pi-wifi` keeps recovering any `failed (no-secrets)` the setting misses. Whether its
period can grow is read from the archive at the next walk of part 6 or part 9, as
lockouts per hour the board was up, before and after D1.

## Rejected alternatives

| Option | Why not | Reopens if |
|---|---|---|
| **`802-11-wireless.band a`**, 5 GHz only | the 5 GHz link is −71 to −83 dBm, and the firmware's own roam is not bound by NetworkManager's band | D1 fails and the 5 GHz signal improves |
| **`802-11-wireless.bssid`**, one BSS | the firmware's own roam is not bound by it either, and it pins the board to one band's margin | D1 fails |
| **`802-11-wireless-security.pmf`** | it changes what the Pi sends, not the AP's element the supplicant checks | never |
| **`802-11-wireless.powersave` off** | the failure is a deterministic element mismatch, not a timing loss | a lockout appears without a firmware roam before it |
| **The same WPA mode on both bands, or band steering off, on the FRITZ!Box** | the AP is the operator's, not this repository's; it stays a note for the operator | D1 fails, or the operator changes the AP for reasons of its own |
| **No change**, `pi-wifi` alone | a lockout costs about three minutes offline (ADR 0036), and the cause is now known and one line away | never |

## Consequences

- **Good:** the event behind every lockout in the archive no longer happens on the host.
- **Good:** one line in one file, reverted by deleting it and rebooting.
- **Bad:** a host file outside `deploy/`, so a new SD card needs it by hand, from
  `docs/manual-steps/raspberry-pi-host.md`.
- **Bad:** it takes effect only at a reboot, and a Wi-Fi-only board that came up without
  Wi-Fi would need hands-on access.
- **Bad:** whether it works is read from the archive later, not confirmed in a sitting.

## Confirmation

- D1: `docs/manual-steps/raspberry-pi-host.md`, *The link this host is on*, states the file
  and the reading after a boot.
- D2: ADR 0036 and #764's last *Done when* item.

## Follow-ups

None filed: the host change is a manual step recorded with this ADR, and the later
before-and-after reading is #764's own.

## Sources

Read on 2026-12-21.

- #764, [the reading](https://github.com/MichaelWeinhold/home_monitoring/issues/764#issuecomment-7924005274),
  2026-12-21.
- James Prestwood, [brcmfmac: Getting IEs from CMD_ROAM](https://lore.kernel.org/all/f38178e49d50486bbf29e46b1514b92ff8681814.camel@gmail.com/T/),
  linux-wireless, 2021.
- #545, *the Pi's Wi-Fi gives up for good after a failed rekey*, 2026-10-27.
