# Manual steps

Console work that cannot be scripted. Keep this list current: when a PR needs a
console action to go with it, the step is added here in the same PR.

Status legend: `[ ]` open, `[x]` done.

## Google — Gmail + Calendar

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
- [ ] Put client ID and secret into `.env` as `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET`.
- [ ] Run the one-time consent flow on the Pi; the refresh token is stored
      encrypted in the state DB, not in `.env`.

## Microsoft — Outlook mail + calendar via Graph

Personal outlook.com accounts no longer support IMAP basic auth, so Graph is the
only path.

- [ ] Azure Portal → **App registrations** → New registration.
- [ ] Supported account types: **Personal Microsoft accounts only** (`consumers`).
- [ ] Authentication → **Allow public client flows = Yes** (required for the
      device-code flow; a headless Pi has no browser).
- [ ] API permissions → Microsoft Graph → **Delegated**: `Mail.Read`,
      `Mail.ReadWrite`, `Mail.Send`, `Calendars.Read`, `offline_access`.
- [ ] No client secret — this is a public client. Only `MS_CLIENT_ID` goes in `.env`.
- [ ] Run the device-code login once and grant consent.

## Telegram

- [ ] BotFather → `/newbot` → save the token as `TELEGRAM_BOT_TOKEN`.
      Use a **separate bot** from the RasperyPi alert bot.
- [ ] Send the new bot a message, then read your numeric chat ID from
      `https://api.telegram.org/bot<TOKEN>/getUpdates` → `TELEGRAM_CHAT_ID`.
- [ ] BotFather → `/setcommands` for the bot:
      ```
      briefing - Run today's briefing now
      tasks - Show open tasks
      why - Show the mail behind a task
      snooze - Defer a task
      audit - Recent agent actions
      ```
- [ ] BotFather → `/setprivacy` → **Enable** (the bot only ever needs your DMs).

## LLM providers

Only the ones enabled in `config.toml` `[llm]`.

- [ ] Anthropic Console → API key → `ANTHROPIC_API_KEY`.
- [ ] Google AI Studio → API key → `GEMINI_API_KEY`.
- [ ] Ollama on the Pi: `ollama pull qwen3:1.7b`, confirm `OLLAMA_HOST` reachable.

Open-Meteo needs no key or account.

## Raspberry Pi host

- [ ] `sudo useradd --system --no-create-home briefing`
- [ ] `sudo mkdir -p /var/lib/briefing-agent /var/log/briefing-agent`
- [ ] `sudo chown briefing:briefing /var/lib/briefing-agent /var/log/briefing-agent`
- [ ] Generate the at-rest key and put it in `.env` as `TOKEN_ENCRYPTION_KEY`:
      ```bash
      python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())"
      ```
- [ ] `chmod 600 .env` and `chown briefing .env`
- [ ] Set `latitude` / `longitude` in `config.toml` (currently a Munich placeholder).
- [ ] Confirm the Pi's timezone matches `[general] timezone`.

## GitHub

- [ ] Branch protection on `main`: require the PR checks, disallow direct pushes.
      This backs the "never merge without review" rule in `CLAUDE.md` at the
      server side rather than by convention alone.
- [ ] Branch protection on `production`: require the PR checks, disallow direct
      pushes, and allow only `main` to be merged in. `production` is what the Pi
      runs — see `CLAUDE.md`.
- [ ] ⚠️ **Re-select the required status checks** after the pipeline split. The
      checks moved into a reusable workflow, so their names gained a prefix and
      the old `check` / `secrets` entries no longer match anything. A rule that
      requires a name nothing reports is a rule that never blocks. The two names
      to require on both branches are now:
      ```
      checks / check
      checks / secrets
      ```

## Automatic deployment to the Pi

Blocked on #12 — how a GitHub-hosted pipeline reaches a Pi that is not exposed to
the internet. The `install` job in `production.yml` stays inert until these are
done, so `production` is not held red in the meantime.

- [ ] Settle #12 and record the decision. The job is currently written for a
      self-hosted runner because that needs no inbound exposure; a tunnel or a
      pull-based agent would change the `runs-on` line and the step body.
- [ ] Register a self-hosted runner on the Pi with the labels `self-hosted` and
      `raspberry-pi`. Run it as a user that may `sudo systemctl` — `install.sh`
      needs it.
- [ ] Create a deployment checkout on the Pi, separate from the runner's own work
      directory, holding the real `config.toml` and `.env`. Both are gitignored,
      so `git reset --hard` in the job leaves them alone.
- [ ] Repository variable `PI_DEPLOY_ROOT` — absolute path to that checkout.
- [ ] Repository variable `PI_RUNNER_ENABLED` = `true`. This is the switch that
      arms automatic deployment; leave it unset until the two above are true.
