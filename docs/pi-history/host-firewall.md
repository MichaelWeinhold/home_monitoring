# The host firewall — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *The host firewall*, under #349. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## The host firewall

**Decided in ADR 0012 D9 and applied on 2026-10-10 under #287.**
The Pi drops every inbound connection it was not told to accept, so the next package that
opens a port on every interface is blocked rather than invisible. It accepts:

- loopback;
- replies to connections the Pi opened;
- everything on `tailscale0`;
- ICMP;
- `22/tcp`, which is key-only SSH;
- `5353/udp`, which is mDNS and **load-bearing**, since the preflight resolves
  `rasperypi5.local` through it;
- `41641/udp`, which is tailscaled's direct path;
- DHCP replies.

`sudo systemctl disable --now nftables.service` undoes it, and with the drop-in below that
removes only this table.

**The expected listening set**, as read on 2026-10-10 after the reboot onto 6.18.50.
⚠️ Compare `ss -tulnH` with it at every promotion: a row nobody can account for is the
finding, as `rpcbind` and Cockpit both were. → ADR 0012 D10.

| Socket | What it is | Reachable from |
|---|---|---|
| `0.0.0.0:22`, `[::]:22` | `sshd` | the LAN and the tailnet |
| `0.0.0.0:5353/udp`, `*:5353/udp`, and two ephemeral UDP ports that move every boot | `avahi-daemon`, uid `101` | the LAN |
| `127.0.0.1:1883`, `[::1]:1883` | `mosquitto` | loopback only |
| `127.0.0.1:8080` | `platform-ui` | loopback only |
| `127.0.0.1:631`, `[::1]:631` | `cups` | loopback only |
| `100.69.36.62:443`, `[fd7a:…]:443` | `tailscale serve` → 8080 | the tailnet only |
| `0.0.0.0:41641/udp`, `*:41641/udp` | `tailscaled` | the LAN and the WAN |
| `[fe80::…]:546/udp` | `NetworkManager`, DHCPv6 | link-local |

⚠️ **This section is the operator's.** `sudo nft` is not in the allowlist, so an agent can
prepare it but not apply it. **Apply it only after the *Security updates* section is
finished**, which is D9 condition 1. Be near the board: the fallback is the physical
console, where `tty1` logs `michi` in by itself (*The boot target*). ADR 0012 D9's reopen
condition is a ruleset that has locked the operator out once, so the undo timer below
protects against that.

- [x] Read first, at 23:52 on 2026-10-09, as `michi` without `sudo`. The preflight was
      **7/7** beforehand.

      | Reading | Value |
      |---|---|
      | `ss -tulnH`, LAN-facing | `0.0.0.0:22`, `[::]:22`, `*:5353/udp`, `*:41641/udp`, `[fe80::…]:546/udp`, and two ephemeral UDP ports, `56783` and `37276` |
      | `ss -tulnH`, not LAN-facing | `127.0.0.1` and `[::1]` on `631`, `1883` and `8080`; `100.69.36.62` and `fd7a:…` on `443` and tailscaled's own ports |
      | `nftables.service` | `disabled`, `inactive` |
      | `/etc/nftables.conf` | Debian's stock file, 243 bytes, an empty `inet filter` table that opens with **`flush ruleset`** |
      | `ExecStop=` of `nftables.service` | **`/usr/sbin/nft flush ruleset`** |
      | packages | `nftables 1.1.3-1`, `iptables 1.8.11-2` as `iptables-nft`, `tailscale 1.102.5` |
      | tailscaled | `NetfilterMode` `2` (on), `PORT="41641"` in `/etc/default/tailscaled` |
      | kernel | `6.12.62+rpt-rpi-2712` |

      ⚠️ **The stock file and the stock unit would each break D9 condition 2.** tailscaled
      writes its own chains (`ts-input`, `ts-forward`, `ts-postrouting`) through
      `iptables-nft`, so they live in the same kernel ruleset. `flush ruleset` deletes all of
      them. It would happen once when the file is loaded, and again every time the service
      stops. So the ruleset below is a table of its own, `inet home_filter`, replaced by
      itself on reload and never flushed. The drop-in below changes the stop command to delete
      only that table.

      The two ephemeral UDP ports were `avahi-daemon`'s on the last reading (ADR 0012, the
      #282 amendment). They receive replies to queries the Pi sent, which the
      `established,related` rule accepts.

- [x] The ruleset, checked by the Pi's own `nft` in a throwaway user and network namespace.
      The check used no `sudo`, wrote no file and never touched the host's ruleset. It was
      run with the operator's yes on 2026-10-09:

      ```bash
      ssh rp5 'unshare -rn sh -c "r=\$(cat); printf %s\\\\n \"\$r\" | /usr/sbin/nft -f - && printf %s\\\\n \"\$r\" | /usr/sbin/nft -f - && /usr/sbin/nft list ruleset"' < nftables.conf
      ```

      It loaded twice and listed one table, so a reload replaces the table rather than
      stacking a second copy. Exit 0. `/etc/nftables.conf`, 489 bytes,
      `md5 ccbcfa4556c158c03c8056ddeaf48fb7`:

      ```
      #!/usr/sbin/nft -f

      table inet home_filter
      delete table inet home_filter

      table inet home_filter {
      	chain input {
      		type filter hook input priority filter; policy drop;
      		iif "lo" accept
      		ct state established,related accept
      		ct state invalid drop
      		iifname "tailscale0" accept
      		meta l4proto { icmp, ipv6-icmp } accept
      		tcp dport 22 accept
      		udp dport 5353 accept
      		udp dport 41641 accept
      		udp sport 67 udp dport 68 accept
      		ip6 saddr fe80::/10 udp sport 547 udp dport 546 accept
      	}
      }
      ```

      The empty `table` line before the `delete` makes the delete safe when the table does
      not exist yet. There is no `forward` or `output` chain, because D9 is about inbound
      only. Indentation is tabs.

- [x] **Read again on the day, after *Security updates* was finished and the reboot onto
      6.18.50, at about 00:28 on 2026-10-10.** Two of these are readings ADR 0012 D10 could
      not take, and both gaps close here.

      - `ss -tulnH` showed the same LAN-facing set: `22`, `5353/udp`, `41641/udp` and
        `546/udp`. The two ephemeral ports were now `51255` and `60535`.
      - `sudo ss -tulnp` named every owner:

        | Port | Owner |
        |---|---|
        | `5353/udp` and both ephemeral ports | `avahi-daemon` |
        | `41641/udp` | `tailscaled` |
        | `546/udp` on `fe80::…` | `NetworkManager` (DHCPv6) |
        | `22/tcp` | `sshd` |

      - `sudo nft list ruleset` held only `iptables-nft`'s tables: `ip`/`ip6` `filter`,
        `nat` and `mangle`, with tailscaled's `ts-input`, `ts-forward` and
        `ts-postrouting` chains in them. Nothing else was loaded.
      - `nc -vz 192.168.178.25 111` from the laptop said `Connection refused`.

- [x] Write both files. ⚠️ **The first paste failed, harmlessly.** The terminal indented
      every pasted line by two spaces, so the shell never saw either `EOF` and both
      heredocs ran on. The operator ended them by typing `EOF` at the `>` prompt.
      `/etc/nftables.conf` was left with a trailing `  EOF` line. The drop-in was left with
      the `EOF` line and the two commands that should have followed it, so `daemon-reload`
      and `nft -c` never ran. The service was still `disabled` and nothing was loaded. Each
      file was read back with `cat -A`, then repaired with short lines that cannot wrap:

      ```bash
      sudo sed -i '/^ *EOF$/d' /etc/nftables.conf
      sudo sed -i -e '/^ *EOF$/,$d' -e 's/^ *//' /etc/systemd/system/nftables.service.d/10-home-monitoring.conf
      sudo systemctl daemon-reload
      sudo nft -c -f /etc/nftables.conf && echo CHECK-OK
      ```

      `CHECK-OK`.

      - The drop-in is byte-identical to the block below,
        `md5 7a8d0a872b588c651009ca23a1a3b726`, and `systemctl cat nftables.service`
        shows it after the stock `ExecStop=`.
      - `/etc/nftables.conf` holds the rules above, word for word, indented with two
        spaces instead of tabs, which `nft` does not care about:
        `md5 78e7684cab9a476dd4ccc21712c87de2`.

      ```
      [Service]
      ExecStop=
      ExecStop=/usr/sbin/nft delete table inet home_filter
      ```

      The empty `ExecStop=` clears Debian's `flush ruleset` before the new command is set.
      If a later `nftables` upgrade asks about `/etc/nftables.conf`, answer **N**.

- [x] **Arm the undo, then load.** Run with the first terminal held open, at about 00:34:

      ```bash
      sudo systemd-run --unit=nft-revert --on-active=10min /usr/sbin/nft delete table inet home_filter
      sudo nft -f /etc/nftables.conf && echo LOADED
      ```

      ```
      Running timer as unit: nft-revert.timer
      Will run service as unit: nft-revert.service
      LOADED
      ```

      Unless it is cancelled, the timer deletes the table ten minutes later. That covers a
      lockout that also loses this terminal.

- [x] From the laptop, as the **second** session, at 00:34 to 00:37:

      | Check | Result |
      |---|---|
      | `ssh rp5 true` | ok |
      | `scripts/pi_preflight.py`, whose check 1 resolves `rasperypi5.local` over mDNS | **7/7** |
      | `nc -vz 192.168.178.25 22` | `succeeded` |
      | `nc -vz 192.168.178.25 111` | **`Operation timed out`**, where it said `Connection refused` before the load |
      | the UI over the tailnet | HTTP 200 |
      | `tailscale ping rasperypi5` | `via 192.168.178.25:41641 in 9ms`, a direct path and not a DERP relay |
      | outbound from the Pi | `ping 1.1.1.1` answered; `tailscale netcheck` `UDP: true` |
      | `check-broker` | `it enforces credentials, and this account is accepted` |

      The timeout on 111 is the evidence #287 asked for, where its done criteria said
      "refused". A port nothing listens on answers with a refusal. Under a drop policy it
      answers nothing at all.

      On macOS, `nc -w` does not bound the connect. Use `nc -G3` instead, or a closed port
      hangs for about 75 s.

- [x] Keep it. In the first terminal, at 00:37:

      ```bash
      sudo systemctl stop nft-revert.timer
      sudo systemctl enable --now nftables.service
      systemctl is-enabled nftables.service; systemctl is-active nftables.service
      sudo nft list ruleset | grep -E "^table"
      ```

      `Created symlink '/etc/systemd/system/sysinit.target.wants/nftables.service'`,
      `enabled`, `active`. The tables listed were `ip filter`, `ip nat`, `ip6 filter`,
      `ip6 nat`, `ip mangle`, `ip6 mangle` **and** `inet home_filter`, so starting the
      service flushed nothing of tailscaled's. At 00:37:47 the revert timer was gone,
      `tailscaled` had `NRestarts=0`, the UI answered 200 and the preflight was **7/7**.

- [x] Reboot, attended, at about 00:39, so that the boot order is proved while the
      operator is near the board rather than at the next wake from sleep. SSH answered at
      **00:39:54**.

      - `nftables.service` was `enabled` and `active`, and the system was `running` with no
        failed units: `1.710s (kernel) + 17.005s (userspace)`. Every platform unit,
        `mosquitto`, `tailscaled` and `ssh` was at `NRestarts=0`.
      - Active at, monotonic: `nftables.service` 4.37 s → `network-pre.target` 6.19 s →
        `NetworkManager.service` 8.02 s → `tailscaled.service` 9.03 s. So the table is in
        place before Wi-Fi comes up, and tailscaled adds its chains after it.
      - `sudo nft list ruleset | grep -E "^table"` showed `inet home_filter` and all six of
        `iptables-nft`'s tables.
      - Port 22 was `succeeded` and port 111 `Operation timed out`. The UI answered 200,
        `tailscale ping` went direct via `:41641` in 9 ms, and the preflight was **7/7**.
