# The host firewall

**Decided in ADR 0012 D9 and applied on 2026-10-10 under #287.** The Pi drops every inbound
connection it was not told to accept, so the next package that opens a port on every
interface is blocked rather than invisible.

**State.** `nftables.service` is `enabled` and `active`, and loads one table of its own,
`inet home_filter`, beside the `ip`/`ip6` `filter`, `nat` and `mangle` tables that tailscaled
writes through `iptables-nft`. The table accepts loopback, replies to connections the Pi
opened, everything on `tailscale0`, ICMP, `22/tcp`, `5353/udp` (mDNS, **load-bearing**: the
preflight resolves `rasperypi5.local` through it), `41641/udp` (tailscaled's direct path) and
DHCP replies, and drops the rest. It is in place at about 4 s of boot, before
`NetworkManager`, and tailscaled adds its chains after it.

`/etc/nftables.conf` is `deploy/nftables/nftables.conf` byte for byte, `root:root 755`,
`sha256 873efecd`, and
`/etc/systemd/system/nftables.service.d/10-home-monitoring.conf` is
`deploy/nftables/10-home-monitoring.conf`, `root:root 644`, `sha256 743dc6ae`.
The preflight's check 8 fails when either differs from its tracked file in the checkout.
→ `deploy/nftables/README.md` for why each line is there.

⚠️ **Debian's stock file and stock unit would each delete tailscaled's chains**: the stock
`/etc/nftables.conf` opens with `flush ruleset`, and the stock `ExecStop=` is
`nft flush ruleset`. Hence a table of its own, and the empty `ExecStop=` that clears the stock
command before setting the new one. If an `nftables` upgrade asks about `/etc/nftables.conf`,
answer **N**.

**The expected listening set.**
⚠️ Compare `ss -tulnH` with it at every promotion: a row nobody can account for is the
finding, as `rpcbind` and Cockpit both were. → ADR 0012 D10.

| Socket | What it is | Reachable from |
|---|---|---|
| `0.0.0.0:22`, `[::]:22` | `sshd` | the LAN and the tailnet |
| `0.0.0.0:5353/udp`, `*:5353/udp`, and two ephemeral UDP ports that move every boot | `avahi-daemon`, uid `101` | the LAN |
| `127.0.0.1:1883`, `[::1]:1883` | `mosquitto` | loopback only |
| `127.0.0.1:8080` | `platform-ui` | loopback only |
| `100.69.36.62:443`, `[fd7a:…]:443` | `tailscale serve` → 8080 | the tailnet only |
| `0.0.0.0:41641/udp`, `*:41641/udp` | `tailscaled` | the LAN and the WAN |
| `100.69.36.62:59956`, `[fd7a:…]:52118` | `tailscaled`'s peer API, ports of its own choosing that `tailscale status --json` names as `Self.PeerAPIURL` | the tailnet only |
| `[fe80::…]:546/udp` | `NetworkManager`, DHCPv6 | link-local |

**Reproduce.** ⚠️ **The operator's**: `sudo nft` is not in the allowlist. Only after
[*Security updates*](security-updates.md) is finished (D9 condition 1), and **near the board**: the fallback is the
physical console, where `tty1` logs `michi` in by itself ([*The boot target*](boot-target.md)). An agent may
check the ruleset without `sudo`, in a throwaway namespace that touches nothing on the host:

```bash
ssh rp5 'unshare -rn sh -c "r=\$(cat); printf %s\\\\n \"\$r\" | /usr/sbin/nft -f - && printf %s\\\\n \"\$r\" | /usr/sbin/nft -f - && /usr/sbin/nft list ruleset"' < deploy/nftables/nftables.conf
```

Loaded twice and one table listed is the pass. Then copy both files to `~` from a named
revision and compare the `sha256` at both ends, as [*1. The sudoers allowlist*](ssh-and-sudo.md#1-the-sudoers-allowlist) does, and in
the operator's terminal:

```bash
sudo install -o root -g root -m 755 ~/nftables.conf /etc/nftables.conf
D=/etc/systemd/system/nftables.service.d
sudo install -D -o root -g root -m 644 ~/10-home-monitoring.conf $D/10-home-monitoring.conf
rm ~/nftables.conf ~/10-home-monitoring.conf
sudo systemctl daemon-reload
sudo nft -c -f /etc/nftables.conf && echo CHECK-OK
sudo systemd-run --unit=nft-revert --on-active=10min /usr/sbin/nft delete table inet home_filter
sudo nft -f /etc/nftables.conf && echo LOADED
```

Keep that terminal open and check from a **second** session (**Verify**). Then keep it:

```bash
sudo systemctl stop nft-revert.timer
sudo systemctl enable --now nftables.service
```

and reboot, attended, so the boot order is proved while someone is near the board.

⚠️ Arm the revert timer before loading: it deletes the table ten minutes later unless
stopped, which covers a lockout that also loses the first terminal.

**Verify**, from the laptop:

- `ssh rp5 true`, and the preflight **8/8**: its check 1 goes through mDNS, and its
  check 8 compares both installed files with the checkout;
- `nc -G3 -vz <LAN address> 22` succeeds and `nc -G3 -vz <LAN address> 111` **times out** —
  a drop answers nothing, where a closed port refuses. On macOS `nc -w` does not bound the
  connect, so use `-G3`;
- the UI answers `200` over the tailnet, and `tailscale ping rasperypi5` goes direct via
  `:41641`, not through a DERP relay;
- on the Pi, `sudo nft list ruleset | grep -E "^table"` lists `inet home_filter` and all six
  `iptables-nft` tables.

**Undo.** `sudo systemctl disable --now nftables.service`, which with the drop-in removes only
this table.
