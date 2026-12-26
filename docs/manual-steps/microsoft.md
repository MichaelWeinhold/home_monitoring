# Microsoft — Outlook mail + calendar via Graph

Personal outlook.com accounts no longer support IMAP basic auth, so Graph is the
only path.

- [ ] Azure Portal → **App registrations** → New registration.
- [ ] Supported account types: **Personal Microsoft accounts only** (`consumers`).
- [ ] Authentication → **Allow public client flows = Yes** (required for the
      device-code flow; a headless Pi has no browser).
- [ ] API permissions → Microsoft Graph → **Delegated**: `Mail.Read`,
      `Mail.ReadWrite`, `Mail.Send`, `Calendars.Read`, `offline_access`.
- [ ] No client secret — this is a public client. Store the client ID alone, for the unit
      that reads Graph once one does; `briefing-agent` loads none (#964).
- [ ] Run the device-code login once and grant consent.
