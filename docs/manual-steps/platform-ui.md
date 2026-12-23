# Reaching the platform UI

Decided in `docs/adr/0005-platform-ui-frontend.md` (D6, D7).

**State.** `platform-ui.service` is installed by `install.sh` like every other unit, runs as
`briefing` under `home-monitoring.target`, carries the `platform` broker credential, and binds
**`127.0.0.1:8080` only**. It is reached two ways:

- **Over the tailnet**, at `https://rasperypi5.taila0f772.ts.net`, signed in. `tailscaled`
  terminates TLS and injects `Tailscale-User-Login`; the tailnet's login is
  `MichaelWeinhold@github`.
- **Over an SSH local forward**, read-only, needing nothing installed:

  ```bash
  ssh -L 8080:127.0.0.1:8080 rp5          # then http://127.0.0.1:8080
  ```

  ⚠️ That path carries no `Tailscale-User-Login`, so the unit controls and the power form do
  not appear. A client on it can send the header itself; that is not a hole, because whoever is
  on that forward is `michi`. → ADR 0005 D7, as amended under #100.

**Verify** after any install that touches the unit:

```bash
systemctl show -p ActiveState,SubState,NRestarts platform-ui.service
systemctl list-dependencies home-monitoring.target
ss -ltn | grep 8080
```

`active`, `running`, an `NRestarts` that does not move, both units under the target, and
exactly one listener, `127.0.0.1:8080` — nothing on `0.0.0.0`, `[::]` or the LAN address.

## No frontend toolchain on the Pi

**State.** Node and npm are not installed, and `/tmp/ui-spike` does not exist. ADR 0041's
measurements ran there as `michi` on `127.0.0.1:8090` and removed it, with Node unpacked
into it rather than installed; no platform unit was touched. `install.sh` brings in the
pinned Node and the build under #836, which replaces this section. → ADR 0041, D2 and D3.

**Verify.**

```bash
command -v node npm; ls -d /tmp/ui-spike; ss -tln | grep 8090
```

All three print nothing but `ls`'s *No such file or directory*.

## The tunnel, under #161

The operator's: `apt` and `sudo` outside the allowlist ask for a password. Applied on 2026-10-06.

**State.** `tailscale` from `pkgs.tailscale.com` on the Pi, node `rasperypi5`, `100.69.36.62`,
user-owned and **untagged**, **key expiry disabled** (`KeyExpiry: None`). Serve is enabled on
the tailnet and publishes one entry, `https://rasperypi5.taila0f772.ts.net` → `proxy
http://127.0.0.1:8080`, tailnet only. The tailnet also carries SSH to the Pi through `sshd`'s
existing listener, with no new one (ADR 0004 D9, amended under #198). The laptop
(`macbook-pro-von-michi`, Standalone build) and the phone are on the same tailnet. **The
laptop's tunnel is off in its normal state**, switched on only when the UI or the tailnet SSH
alias is wanted.

**Reproduce**, on the Pi:

```bash
curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.noarmor.gpg \
  | sudo tee /usr/share/keyrings/tailscale-archive-keyring.gpg >/dev/null
curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.tailscale-keyring.list \
  | sudo tee /etc/apt/sources.list.d/tailscale.list
sudo apt-get update && sudo apt-get install -y tailscale
sudo tailscale up
sudo tailscale serve --bg 8080
```

`tailscale up` prints a sign-in URL to approve elsewhere. The first `serve` refuses with
`Serve is not enabled on your tailnet` and prints the link that enables it, certificates
included. Then, in the admin console: *Machines → `rasperypi5` → Disable key expiry*.

⚠️ Not Tailscale's `curl … | sh` one-liner: it pipes a remote script into a root shell, and the
commands above are what it does, visibly.

⚠️ **Disable key expiry, or the UI goes dark on its own** 180 days later, with the cause six
months upstream of the symptom. Re-read `KeyExpiry` from the node afterwards, not the console.

⚠️ Never `tailscale funnel`: it publishes to the internet, which ADR 0005 D6 rejects.

⚠️ On the laptop, `brew install --cask tailscale-app` needs a terminal for `sudo`. From a
non-interactive shell, `brew fetch --cask tailscale-app` and `open` the `.pkg` instead.

**Verify.**

- On the Pi, `ss -ltn`: `8080` still `127.0.0.1` only, and every new listener on a tailnet
  address (`100.64.0.0/10`, `fd7a:115c:a1e0::/48`), none on `0.0.0.0` or the LAN address.
- From the tailnet, `https://rasperypi5.taila0f772.ts.net/` answers `200` and the header reads
  *Signed in as …*; `/status/stream` delivers `retry: 500` and a `status` event without
  buffering.
- From the LAN without Tailscale, all three refuse: `http://<LAN address>:8080/` and
  `https://<LAN address>/` cannot connect, and the MagicDNS name does not resolve.
- From a phone **on mobile data with Wi-Fi off**, the page loads signed in. That one is the
  operator's: no session here can reach a phone.

**Undo.** `tailscale serve --https=443 off`; `sudo apt-get purge tailscale` and delete the
keyring and the list file.
