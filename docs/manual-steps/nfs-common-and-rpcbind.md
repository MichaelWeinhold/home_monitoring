# nfs-common and rpcbind

**Decided in ADR 0012 D3, amended, and applied on 2026-10-09 under #282.** `rpcbind` was on
`0.0.0.0:111` because the NFS client was installed, on a host that mounts and serves no NFS.

**State.** Not installed: `nfs-common`, `rpcbind`, `libnfsidmap1`, and the desktop
metapackages that depended on `nfs-common` — `rpd-common`, `rpd-x-core`, `rpd-wayland-core` —
with `pcmanfm`. Nothing listens on `111`. The desktop programs themselves (`labwc`, `lightdm`,
`lxpanel-pi`, …) are still installed, and 67 of their packages sit in `apt-get -s autoremove`,
left on purpose ([*The boot target*](boot-target.md)).

**Reproduce.** The operator's:

```bash
sudo systemctl disable --now rpcbind.socket rpcbind.service nfs-blkmap.service
sudo apt purge nfs-common rpd-common rpd-x-core rpd-wayland-core pcmanfm
sudo apt purge rpcbind libnfsidmap1
```

⚠️ `rpd-common` lists `nfs-common` in `Depends:`, so purging the NFS client takes the desktop
metapackages with it and leaves `rpcbind` merely orphaned. Read `apt-get -s remove --purge
nfs-common` first. `network-manager` and `wpasupplicant`, the only link, are `apt-mark manual`
and must not be in that list.

⚠️ Purge `rpcbind` by name, never through a blanket `autoremove`: that takes the desktop too.

**Verify.** `ss -tulnH` has lost exactly the `111` rows and gained none, `dpkg -l` knows neither
`rpcbind` nor `libnfsidmap1`, and the preflight is **7/7**.

**Undo.** `sudo apt install nfs-common rpd-wayland-core rpd-x-core`.

→ `docs/pi-history/nfs-common-and-rpcbind.md` for the record.
