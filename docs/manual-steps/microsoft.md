# Microsoft — Outlook mail + calendar via Graph

Personal outlook.com accounts no longer support IMAP basic auth, so Graph is the
only path.

- [ ] Azure Portal → **App registrations** → New registration.
- [ ] Supported account types: **Personal Microsoft accounts only** (`consumers`).
- [ ] Authentication → **Allow public client flows = Yes** (required for the
      device-code flow; a headless Pi has no browser).
- [ ] API permissions → Microsoft Graph → **Delegated**: `Mail.Read`,
      `Mail.ReadWrite`, `Mail.Send`, `Calendars.Read`, `offline_access`.
- [ ] No client secret — this is a public client. Only `agent.ms-client-id` is stored.
- [ ] Run the device-code login once and grant consent.

## Microsoft — giveaway triage

An app registration of its own, separate from the agent's: it can move mail but has no
`Mail.Send`.

**State.** App `giveaway-triage`, personal accounts only, public client flows on, delegated
`Mail.ReadWrite`, `User.Read` and `offline_access`, no secret. Its client ID is in
`[giveaways] client_id`; the token is `token.json` in the profile's `giveaways` state
directory, mode 0600.

**Reproduce.** The operator, in the Azure portal: register the app with those settings, then
`uv run giveaways login` and sign in as the `[giveaways] mailbox`.

**Verify**: `uv run giveaways whoami` prints that mailbox.
