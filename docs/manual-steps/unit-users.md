# One user and one state directory per unit

- [x] **Moved on 2026-10-29, in the promotion of `fe85555`.** Six unit users exist, each
      writes only its own `/var/lib/<unit>`, and polkit's grant is `platform-ui`'s.
      → `docs/pi-history/unit-users.md` for how; `docs/pi-history/raspberry-pi-host.md`,
      *The promotion of `fe85555`, 2026-10-29*, for the run.
