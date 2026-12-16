# Reaching the Pi from a laptop — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *Reaching the Pi from a laptop*, under #548. → kit ADR 0010, D2.
What is still true is stated there; this is the record of how it was measured,
kept for whoever follows a pointer here. It is not required reading.

## Moved under #548, 2026-10-27

Verbatim from `docs/MANUAL_STEPS.md`, *Reaching the Pi from a laptop*, as it stood at `5b15f19`.

⚠️ **Give that entry `HostKeyAlias rasperypi5.local`.** A host key is trusted per
hostname, so the same Pi under its tailnet name is an *unknown host* and
`StrictHostKeyChecking=yes` fails rather than prompting. Measured on 2026-10-07 with
`ssh-keygen -F`: three entries for `rasperypi5.local`, and **none** for the MagicDNS
name or for `100.69.36.62`. `HostKeyAlias` points the check at the name that was
already verified at home, which is better than accepting a fresh fingerprint from a
network you are not on.
