# nfs-common and rpcbind — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *nfs-common and rpcbind*, under #349. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## nfs-common and rpcbind

**Decided in ADR 0012 D3, amended, and applied on 2026-10-09 under #282.** `rpcbind` was
on `0.0.0.0:111` over TCP and UDP because the NFS client `nfs-common` was installed, on a
host that mounts no NFS and serves none.

⚠️ **It was not the clean removal D3 described.** `rpd-common`, the Raspberry Pi desktop's
core metapackage, lists `nfs-common` in its `Depends:`, so purging `nfs-common` also purges
`rpd-common`, `rpd-x-core`, `rpd-wayland-core` and `pcmanfm` — and removes **nothing** from
`rpcbind`, which is only left orphaned beside the whole desktop. Asked of the operator on
2026-10-09: nobody uses a screen on this Pi, so the host goes headless, and that answer is
#285's as well. The desktop programs themselves (`labwc`, `lightdm`, `lxpanel-pi`, …) were
**left installed**; `sudo apt install nfs-common rpd-wayland-core rpd-x-core` puts all of it
back.

Run on the Pi as `michi`, in the operator's own terminal. `scripts/pi_preflight.py` was
**7/7** at 21:40 beforehand.

- [x] Read first. All three units `enabled active`; `rpcinfo -p` listed only the portmapper
      itself; `rpc-statd` inactive. The dry run is where the coupling showed:

      ```bash
      apt-get -s remove --purge nfs-common
      ```

      `REMOVED: nfs-common pcmanfm rpd-common rpd-wayland-core rpd-x-core`, with `rpcbind`
      only in the *no longer required* list. `network-manager` and `wpasupplicant` — the
      Pi's only link is Wi-Fi — are `apt-mark` **manual**, and neither they nor
      `openssh-server` nor `avahi-daemon` were in that list.

- [x] Stop the listeners first:

      ```bash
      sudo systemctl disable --now rpcbind.socket rpcbind.service nfs-blkmap.service
      ```

      It removed the `sockets.target.wants`, `nfs-client.target.wants` and
      `multi-user.target.wants` links. The "triggering units are still active" warning is
      the order the three were named in: at 22:15 all three were `inactive` and nothing was
      on `111`.

- [x] Purge the five the dry run named, **by name**:

      ```bash
      sudo apt purge nfs-common rpd-common rpd-x-core rpd-wayland-core pcmanfm
      ```

      `Removing: 5`, 5,163 kB freed. `update-alternatives` moved `x-session-manager` to
      `lxsession`, and `dpkg` left `/usr/share/raspi-ui-overrides/applications` behind as
      not empty.

- [x] ⚠️ Read `autoremove` with `-s` first, then purge **by name** — the *Cockpit*
      precedent:

      ```bash
      apt-get -s autoremove | grep -E '^Remv' | wc -l
      apt-get -s purge rpcbind libnfsidmap1
      sudo apt purge rpcbind libnfsidmap1
      ```

      `-s autoremove` offered **69**: `rpcbind`, `libnfsidmap1` and the 67 desktop
      packages the four metapackages had held. Only the two were purged (`Removing: 2`,
      569 kB). The 67 are **still queued**, so a blanket `autoremove` now takes the desktop —
      which on a headless host is not a loss, and is still a decision for #285 rather than a
      side effect of anything else. `libnfsidmap1` had no installed reverse dependency.

- [x] Confirm it, which is #282's *Done when*. Read at 22:17, from the laptop:

      ```bash
      ssh rp5 'ss -tulnH'
      HOME_MONITORING_PI_HOST=rp5 HOME_MONITORING_PI_ROOT=/srv/home_monitoring \
          uv run python scripts/pi_preflight.py
      ```

      Against the 21:40 reading `ss -tulnH` lost **exactly the four `111` rows** and gained
      none; `dpkg -l` no longer knows `rpcbind` or `libnfsidmap1`. The preflight is **7/7**,
      `avahi-daemon`, `NetworkManager` and `ssh` are `active`, and `systemctl get-default`
      is still `graphical.target` — the boot target is #285's change, not this one. The two
      UDP sockets that survived were named in `docs/pi-history/2026-10-09-audit.md`: avahi's.
