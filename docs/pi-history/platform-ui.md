# Reaching the platform UI — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *Reaching the platform UI*, under #349. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## Reaching the platform UI

Decided in `docs/adr/0005-platform-ui-frontend.md` (D6, D7).

`platform-ui.service` is installed by `deploy/systemd/install.sh` like every other unit —
there is no hand-written unit file and no step here that writes one. It runs as `briefing`,
the one platform service account, confined per ADR 0001 D10 and grouped by
`home-monitoring.target` per D3. Its broker credential is the `platform` account already in
`.env`; see *The credential every platform service carries*.

- [x] Verify the unit after the first install that carries it, which is where the binding
      stops being a claim the code makes about itself:

      ```bash
      systemctl show -p ActiveState,SubState,NRestarts platform-ui.service
      systemctl list-dependencies home-monitoring.target
      ss -ltn | grep 8080
      ```

      `ActiveState=active`, `SubState=running` and an `NRestarts` that does not move; the
      target listing holds both units; and `ss` shows `127.0.0.1:8080` and **nothing on
      `0.0.0.0` or the LAN address**. A binding nobody measured is a binding that is not
      there.

      Done on 2026-10-06, on the promotion of `932b665`. `install.sh` ended
      `home-monitoring.target, briefing-agent.service and platform-ui.service installed from
      /srv/home_monitoring and running`, and printed the symlink move that made the target real:
      `Removed '/etc/systemd/system/multi-user.target.wants/briefing-agent.service'` followed by
      both units linked into `home-monitoring.target.wants`. That move is `reenable`'s whole
      reason, and it is the one part of this deploy `enable` would have left half-done.
      Both units then read `ActiveState=active SubState=running NRestarts=0`, the target read
      `active` with `briefing-agent.service` and `platform-ui.service` under it, and `ss -ltn`
      showed exactly one listener on 8080 — `127.0.0.1:8080`, with no `0.0.0.0` and no `[::]`
      line beside it. The other listeners were 22, 111, 631 and mosquitto on 1883; nothing new
      appeared on the LAN.
- [x] Load the page over the SSH local forward and confirm it is read-only there. Done on
      2026-10-06 over `ssh -L 8080:127.0.0.1:8080 rp5`: `/` answered `200` with the three
      headers the app sets — `default-src 'self'; frame-ancestors 'none'`, `no-referrer`,
      `nosniff` — and the header block read *Read-only. Open through the tailnet to act.*,
      because the forward carries no `Tailscale-User-Login`. `/status/stream` opened with
      `retry: 500` and pushed a `status` event carrying the rendered strip, `platform-ui
      online, just now`. Sending the header by hand on the same forward flipped the page to
      *Signed in as …*, which is D7 as written and not a hole: whoever is on that forward is
      `michi`. → ADR 0005 D7, as amended under #100.

### The tunnel, under #161

The Pi measured on 2026-10-06: Debian 13 trixie, arm64, no `tailscale` and no `tailscaled`,
and apt sources `backports.list`, `debian.sources`, `raspi.sources`. Every step below is a
human's — `apt` and `sudo` outside the deploy allowlist ask for a password, and a
non-interactive `ssh` command has no terminal to answer with.

- [x] Add Tailscale's apt source and install it on the Pi. **Not** the `curl … | sh`
      one-liner Tailscale documents: it pipes a remote script into a root shell, and the
      three commands below are what that script does, visibly.

      ```bash
      curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.noarmor.gpg \
        | sudo tee /usr/share/keyrings/tailscale-archive-keyring.gpg >/dev/null
      curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.tailscale-keyring.list \
        | sudo tee /etc/apt/sources.list.d/tailscale.list
      sudo apt-get update && sudo apt-get install -y tailscale
      ```

      Both URLs answered `200` when this was written, and the list file is one line:
      `deb [signed-by=/usr/share/keyrings/tailscale-archive-keyring.gpg]
      https://pkgs.tailscale.com/stable/debian trixie main`. This adds a signing key, a
      third-party apt source and a `tailscaled` unit that starts on boot. **Reversible** —
      `sudo apt-get purge tailscale` and deleting the two files — and nothing is joined to
      any tailnet until the next box.
      Done on 2026-10-06: `tailscale 1.102.5`, commit `8908149`.
- [x] `sudo tailscale up`. On a headless host it prints a sign-in URL to open in a browser
      elsewhere; the Pi joins the tailnet once that is approved. Note the machine name and
      the `100.x` address it is given, because the next boxes are measured against them.
      Done on 2026-10-06. The node is `rasperypi5`, `100.69.36.62`, MagicDNS name
      `rasperypi5.taila0f772.ts.net`, owned by the login account and **not tagged**. The
      next box is a consequence of that last fact.
- [x] ⚠️ **Disable key expiry on `rasperypi5`, or the UI goes dark on its own.** A
      user-owned, untagged node gets the tailnet's default 180-day key expiry, and when the
      key expires "connections to/from the given endpoint stop working" — so the UI becomes
      unreachable for no visible reason and the cause is six months upstream of the symptom.
      Measured on 2026-10-06 rather than assumed: `tailscale status --json` reported
      `Tags: None` and `KeyExpiry: 2027-04-04T16:54:37Z`, which is 180 days out to the hour.
      Admin console → Machines → `rasperypi5` → **Disable key expiry**. A tag would do it as
      well — tagged devices have expiry disabled by default — but tagging needs a
      `tagOwners` entry in the tailnet ACL, so it is the better shape and the longer errand.
      **Re-read `KeyExpiry` afterwards**; the console saying so is not the same as the node
      reporting it.

      Done on 2026-10-06, and re-read from the node rather than from the console:
      `tailscale status --json` now reports `KeyExpiry: None` and `Expired: None` for
      `rasperypi5`, where it had read `2027-04-04T16:54:37Z` an hour earlier. The node is
      still untagged, so a future tagged re-registration would inherit expiry-disabled by
      default and this box would stop needing a human.
- [x] Enable serve on the tailnet. This turns out to need no separate MagicDNS or HTTPS
      visit: `tailscale serve` refuses the first time with `Serve is not enabled on your
      tailnet` and prints a `https://login.tailscale.com/f/serve?node=…` link that enables
      the feature, HTTPS certificates included. Done on 2026-10-06 through that link. It is
      still a web page and not a command, which is why it keeps a box.
- [x] Install Tailscale on the phone and the laptop that open the UI, and sign them into the
      same tailnet. Done on 2026-10-06. The laptop runs the **Standalone** variant, which is
      the one Tailscale recommends — more features than the App Store build, no Apple ID, and
      security updates that do not wait on App Store review. `brew install --cask
      tailscale-app` stages exactly that `.pkg`.

      ⚠️ **The install needs a terminal, and failed once for the lack of one.** The cask runs
      `installer` under `sudo`, which has nowhere to read a password from in a
      non-interactive shell: `sudo: a terminal is required to read the password`. Homebrew
      then purges the staged cask, so nothing is left half-installed. Either run the `brew`
      command in a real terminal, or let the graphical installer ask — `brew fetch --cask
      tailscale-app` leaves the `.pkg` in `~/Library/Caches/Homebrew/downloads/` and `open`
      on it brings up the normal password dialog. The second route is what worked here.

      The laptop joined as `macbook-pro-von-michi`, `100.125.0.43`, with the CLI at
      `/usr/local/bin/tailscale`; `tailscale dns status` reported MagicDNS enabled
      tailnet-wide with suffix `taila0f772.ts.net`. The phone joined too, and the operator
      confirmed the UI loads on both.

      ⚠️ **The laptop's tunnel was then switched off on purpose**, because it is only wanted
      when the UI is. So `tailscale status` on the laptop reads `Tailscale is stopped` and the
      MagicDNS name does not resolve from it — which is the expected state, not a fault, and
      it is why the box below could not be measured from the laptop either.
- [x] `sudo tailscale serve --bg 8080`, once `platform-ui.service` is running — so
      `tailscaled` terminates TLS and proxies to the loopback port. Do **not** use
      `tailscale funnel`, which publishes to the internet and ADR 0005 D6 rejects outright.
      `tailscale serve status` then prints the URL the phone opens.
      Done on 2026-10-06: `https://rasperypi5.taila0f772.ts.net` → `proxy
      http://127.0.0.1:8080`, `tailnet only`. Undoing it is
      `tailscale serve --https=443 off`.
- [x] Measure what that changed on the Pi, rather than assuming it:

      ```bash
      ss -ltn
      systemctl is-active tailscaled
      ```

      8080 has to still be `127.0.0.1` and nothing else, and **no new listener may appear on
      `0.0.0.0` or the LAN address**. `tailscaled` serves on the tailnet address; if a LAN
      listener turns up here, `tailscale serve` is not doing what D6 assumed and the step
      stops until that is understood.

      Measured on 2026-10-06, and D6's assumption holds. `8080` was still `127.0.0.1:8080`
      and nothing else. Four listeners were new, and **every one of them is bound to a
      tailnet address, not to `0.0.0.0` and not to the LAN address**: `100.69.36.62:443` and
      `[fd7a:115c:a1e0::3639:243f]:443` are `serve`'s TLS endpoint, and
      `100.69.36.62:59956` with `[fd7a:115c:a1e0::3639:243f]:52118` are `tailscaled`'s own.
      `100.64.0.0/10` and `fd7a:115c:a1e0::/48` are Tailscale's ranges, reachable only
      inside the tailnet. The pre-existing `0.0.0.0` listeners — 22 and 111 — were there
      before and are untouched. `tailscaled` read `active`.
- [x] Confirm from a phone **off the home network** that the UI loads over the tailnet URL,
      and that the header block now reads *Signed in as …* rather than *Read-only*. This is
      the first time `Tailscale-User-Login` arrives from `tailscaled` instead of from a
      hand-written `curl` header, so it is the first real exercise of ADR 0005 D7. **This
      box stays a person's**: no session on the laptop can reach a phone, and a report
      claiming it is not evidence.

      Confirmed by the operator on 2026-10-06, on **mobile data with Wi-Fi off** — which is
      the part that matters, because on home Wi-Fi the page could load for reasons that have
      nothing to do with the tunnel. The page showed the signed-in header rather than
      *Read-only*. **This is an operator observation, not a measurement from this
      repository**, and it is recorded as such: `tailscale serve` is what injected the
      header, and nothing in the checkout can see a phone to confirm it independently.

      The same claim was then measured from the laptop, once its tunnel was switched back
      on, and this part is a measurement: `https://rasperypi5.taila0f772.ts.net/` answered
      `HTTP/2 200` with the app's three headers, and the header block read **`Signed in as
      MichaelWeinhold@github`**. That identity came from `tailscaled`, not from a
      hand-written `curl` header, so ADR 0005 D7 has now run end to end for real. Note the
      shape of it — the tailnet account is GitHub-backed, so the login is
      `<user>@github` with no dot in the domain part, and `home_platform.ui.identity`'s
      allowlist accepts it because it requires an `@` and bounded lengths rather than a
      hostname. A stricter pattern demanding a dot would have rejected the only identity
      this tailnet issues.

      **SSE survives the proxy**, which was the risk worth checking and not assuming: a
      proxy that buffered would leave the status strip permanently stale while the page
      looked fine. `/status/stream` over the tunnel delivered `retry: 500` immediately and
      then a `status` event carrying the rendered strip, with no buffering. → ADR 0005 D4.
- [x] Confirm from the LAN, with Tailscale off, that the UI is **not** reachable. A binding
      nobody tested is a binding that is not there.

      Measured on 2026-10-06 from the laptop, on the LAN, with no Tailscale installed on it —
      so "with Tailscale off" was the machine's actual state rather than a toggle. The Pi was
      `192.168.178.25`. All three answers are the negative ones:

      | From the LAN, without Tailscale | Result |
      |---|---|
      | `http://192.168.178.25:8080/` | `curl: (7)` could not connect — the app is loopback-only |
      | `https://192.168.178.25/` | `curl: (7)` could not connect — `serve`'s 443 is not on the LAN either |
      | `https://rasperypi5.taila0f772.ts.net/` | `curl: (6)` could not resolve — MagicDNS answers only inside the tailnet |

      The middle row is the one worth keeping: it is the difference between *the app* binding
      loopback, which a test already asserts, and *the tunnel* adding nothing to the LAN,
      which only the Pi can answer.

**What the tailnet carries besides the UI**, measured on 2026-10-07 from the laptop with its
tunnel on, under #198:

| Asked | Answer |
|---|---|
| `tailscale status` | `rasperypi5` at `100.69.36.62`, as recorded above a day earlier |
| `dscacheutil -q host -a name rasperypi5.taila0f772.ts.net` | `100.69.36.62` |
| `tailscale ping rasperypi5` | `pong` over a **direct** path, 402 ms, no relay |
| `nc -z 100.69.36.62 22` | **open** — `sshd`'s pre-existing `0.0.0.0:22` answers on the tailnet address too |

So the tailnet carries SSH, and that is what ADR 0004 D9 was amended on: **no new listener**,
no `serve` entry beyond 8080, and no change to the Pi — `serve` publishes the UI, while `ssh`
reaches the host the way a mesh address always could.

⚠️ **The laptop was on the home LAN while this was measured**, so `rasperypi5.local` answered
as well. These rows establish that the tailnet address carries SSH; they do **not** establish
it from a foreign network, which stays an operator observation like the phone's box above.

**The SSH local forward stays**, and is not replaced by any of the above: it needs nothing
installed and it is how the Pi is reached when the tailnet is not.

```bash
ssh -L 8080:127.0.0.1:8080 rp5          # then http://127.0.0.1:8080
```

⚠️ That path carries no `Tailscale-User-Login`, so the UI is read-only over it by design —
the unit controls and the power form do not appear. A client on
that forward can of course send the header itself, which is not a hole and is not a reason
to add a check: whoever is on that forward is `michi`. → ADR 0005 D7, as amended under #100.
