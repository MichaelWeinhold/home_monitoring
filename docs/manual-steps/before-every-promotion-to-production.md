# Before every promotion to `production`

Unlike the rest of `docs/manual-steps/`, this list is not one-time setup — it runs again on
every promotion. The procedure itself is in
`.claude/skills/promoting-to-production/SKILL.md`; what is here is the part no
pipeline can do.

- [ ] Any config change or console action the release needs is written into
      `docs/manual-steps/` **before** the promotion, rather than discovered afterwards at 07:00.

- [ ] Run `uv run python scripts/prompt_audit.py` at the repository root and
      read the report it prints. A tick on this box means a report was read,
      never that a command exited `0`.

      Nobody types the command into a session; it runs headless without pausing.
      → `docs/adr/0003-agent-steering.md`, D9.2 and its amendment.

      → `.claude/skills/promoting-to-production/SKILL.md`, *Before promoting*,
      step 4, for what it runs, what each exit code means, the version it needs
      and which files it reads; `.claude/rules/pipeline.md`, *What is
      deliberately not checked*, for why it is not a CI job.

⚠️ **One line in the install's own validation is expected, and is not a reason to
stop.** `install.sh` runs `pi-sleep check-config` as the operator, who cannot read
`briefing`'s `sleep-schedule.json`, so with a window configured it prints
`window      unknown — … [Errno 13] Permission denied` and exits `0`.
→ [*Halt and RTC wake*](raspberry-pi-host.md#halt-and-rtc-wake), and `docs/adr/0008-scheduled-sleep-and-wake.md`, D10, for why it does not
stop a deploy.

⚠️ **A failed `install.sh` on this host may be the Wi-Fi link or Telegram, not the release.**
A unit that did not report ready because DNS or Telegram did not answer means re-run it, which
is idempotent, before rolling back. → `docs/pi-history/2026-10-09-pi-went-silent.md`.

⚠️ On the deploy that introduces a new entry point, the preflight's check 6 fails **before**
`install.sh` runs, because the install builds the console script. That is expected and not a
reason to stop. → `docs/pi-history/update-check.md`.

⚠️ On the deploy that changes a retained payload's shape, the panel drops the old retained
message as `dropped an invalid payload` until its service publishes again. `install.sh`
restarts the long-running units, which republish; `platform-updates` publishes only at 06:40,
so start it once after the install — [*SSH and sudo on the Pi*](ssh-and-sudo.md) has the command. → #618.
