# Cockpit — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *Cockpit*, under #348. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## Cockpit

**Decided on 2026-10-06 under #64: removed, not bound to loopback.** Cockpit 356 was
installed, enabled and listening on **every interface** on port 9090 — a privileged host
console on the LAN that predates every rule in this repository, and a stricter exposure
than anything ADR 0005 adds. Keeping it behind a `ListenStream=127.0.0.1:9090` drop-in was
the alternative; it was rejected because a tunnel plus an `ssh` session already reaches
everything Cockpit does for this host, so loopback would keep a web stack and a PAM login
path running to duplicate what SSH gives for free.

What is given up, so it is not a surprise later: `cockpit-storaged` and
`cockpit-networkmanager` were a disk and network GUI, and `cockpit-packagekit` was a
visible "updates available" surface. All three become console work. Accepted — a GUI that
changes the host outside this file is a way to break ADR 0004 D2, not only a convenience.
`sudo apt install cockpit` puts it all back if ADR 0005's reopen condition is ever met.

Run on the Pi, as `michi`. ⚠️ **Do this before *SSH and sudo on the Pi*** — that section
takes away passwordless `sudo`, after which every command here needs a password. Nothing
breaks in the other order; it is only the typing.

**Applied on 2026-10-06.** Verified on the Pi: `dpkg -l | grep -i cockpit` lists nothing,
`/usr/share/cockpit` is gone, `systemctl cat cockpit.socket` says `No files found for
cockpit.socket.`, and `ss -tln` shows nothing on 9090. The remaining listeners are `22`,
`111`, `631` (loopback) and `1883` (loopback) — the set ADR 0005 measured, minus 9090.

- [x] Stop it listening **before** removing anything, so there is no half-removed state
      still bound to `*:9090`:

      ```bash
      sudo systemctl disable --now cockpit.socket cockpit.service
      ss -ltn | grep ':9090' || echo 'nothing on 9090'
      ```

- [x] Purge the seven packages **by name**. ⚠️ Not `cockpit*` — a glob hands `apt` whatever
      else the archive happens to call `cockpit-…`, and this is running as root:

      ```bash
      sudo apt purge cockpit cockpit-bridge cockpit-ws cockpit-system \
          cockpit-storaged cockpit-networkmanager cockpit-packagekit
      ```

- [x] ⚠️ **Read the list before confirming** `autoremove`. ⚠️ Read it with `-s` first, and
      purge what you want **by name** — on this host a blanket `autoremove` would have taken
      a package that has nothing to do with Cockpit:

      ```bash
      sudo apt-get -s autoremove                      # read it
      sudo apt purge <the ones you mean>              # then take them by name
      ```

      **What it offered on 2026-10-06**, once the seven were gone — three packages, and the
      third is the one this box is written for:

      | Package | Outcome |
      |---|---|
      | `libevent-pthreads-2.1-7t64` | purged by name |
      | `libpwquality-tools` | purged by name |
      | `libwlroots-0.18` | ⚠️ **left installed**, and still queued — see below |

      ⚠️ **`libwlroots-0.18` is not Cockpit's, and is still pending.** It is an orphan of a
      `labwc` upgrade: installed `labwc` 0.9.2 depends on `libwlroots-0.19 (>= 0.19.0~)` and
      `libwlroots-0.19` is installed alongside it, so removing 0.18 breaks nothing — the
      desktop compositor does not use it. It was left anyway, because a Cockpit removal is
      not the operation that should quietly decide the fate of the desktop stack. Take it by
      name whenever that is actually the intent; what must not happen is a blanket
      `autoremove` deciding it. Recorded here because ADR 0004 D2 wants the Pi derivable
      from the tip of `production` plus this file, and a package pending removal that
      appears in neither is not.

      **`packagekit` and `polkit` did *not* go, and could not have.** An earlier draft of
      this box predicted them as typical pull-ins. `pi-package-session` (0.19),
      `rp-prefapps` (1.10) and `piwiz` (1.6) are all `ii` and each carries a hard
      `packagekit` dependency, so it was never a candidate — `apt-mark showauto packagekit`
      prints it, which means the *dependency* retains it, not the mark. `polkitd`, `pkexec`,
      `lxpolkit` and `mate-polkit` stay for the desktop. Only `cockpit-packagekit`, the
      Cockpit page, went. → #141.

- [x] ⚠️ **Remove `/etc/cockpit`, which `apt` does not take.** `cockpit-ws` generates a
      self-signed TLS certificate and its **private key** at runtime, into
      `/etc/cockpit/ws-certs.d/`. No package owns them — `dpkg -S /etc/cockpit` finds
      nothing — so they survive both `purge` and `autoremove` and sit there as a root-owned
      private key for a service that no longer exists. Found on 2026-10-06, after the
      packages were already gone. By name and with `rmdir`, never `rm -rf` as root:

      ```bash
      sudo rm -f /etc/cockpit/ws-certs.d/0-self-signed.cert \
          /etc/cockpit/ws-certs.d/0-self-signed.key
      sudo rmdir /etc/cockpit/ws-certs.d /etc/cockpit
      ```

      `rmdir` refuses a directory that still holds something, which is the point: it fails
      loudly if there is more in there than this box accounts for.

- [x] Confirm it is gone, which is the evidence and also #64's *Done when*:

      ```bash
      ss -ltn
      systemctl cat cockpit.socket 2>&1 | head -1
      ```

      Nothing on `9090`, and `No files found for cockpit.socket.` The remaining listeners
      should be `22`, `111` (rpcbind, above), `631` (cups, loopback) and `1883`
      (mosquitto, loopback) — the set ADR 0005 recorded, minus 9090. Confirmed 2026-10-06.
      `111` went too on 2026-10-09 — *nfs-common and rpcbind* below.
