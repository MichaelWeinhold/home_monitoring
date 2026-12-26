# Google — Gmail + Calendar

- [ ] Create a Google Cloud project.
- [ ] Enable the **Gmail API** and the **Google Calendar API**.
- [ ] OAuth consent screen: user type **External**, add your account.
- [ ] **Publish the app to Production.** ⚠️ While the consent screen is in *Testing*,
      Google expires refresh tokens after **7 days**. The agent would silently stop
      reading mail once a week. This is the single most common way this setup breaks.
- [ ] Add scopes: `gmail.readonly`, `gmail.compose`, `calendar.readonly`.
      Note: `gmail.compose` also grants send — see `docs/SECURITY.md`, there is no
      draft-only scope on Google.
- [ ] Create an OAuth client ID of type **Desktop app**.
- [ ] Store the client ID and secret as credentials of the unit that reads Gmail, once one
      does; `briefing-agent` loads none (#964).
- [ ] Run the one-time consent flow on the Pi; the refresh token is stored
      encrypted in the state DB, not in `/etc/credstore`.
