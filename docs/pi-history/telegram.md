# Telegram — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *Telegram* and *Telegram — platform alerts*,
under #497. → kit ADR 0010, D2. What is still true is stated there; this is the record of how
each box came to be ticked. It is not required reading.

## Telegram

- [x] BotFather → `/newbot` → store the token as `agent.telegram-bot-token`.
      Use a **separate bot** from the platform notifier's — see below. Evidenced rather
      than recorded at the time: the agent sends `READY=1` only once Telegram answers
      (#248), and it has been ready on every deploy since —
      `docs/pi-history/2026-10-09-pi-went-silent.md` has one that waited on it.
- [x] Send the new bot a message, then read your numeric chat ID from
      `https://api.telegram.org/bot<TOKEN>/getUpdates` → `[telegram] chat_id`. Confirmed
      correct by the operator on 2026-10-10 (#303).
- [x] BotFather → `/setcommands`: register a command when you want it in Telegram's menu,
      not the planned list up front. The agent answers a typed command whether or not it
      is registered, and today it answers only `ping`. Decided 2026-10-10 (#303).
- [x] BotFather → `/setprivacy` → **Enable** (the bot only ever needs your DMs).
      Enabled is the wanted state — no group chat is planned (operator, 2026-10-10,
      #303). New bots start enabled; the status was not read back,
      and BotFather → `/setprivacy` → the bot prints it.

## Telegram — platform alerts

A **second bot**, separate from the briefing agent's. Platform alerts must survive a
broken agent config, and a deploy stops every platform unit, so the path that carries
them cannot depend on this repo's Python being up. See #21.

- [x] BotFather → `/newbot` → store the token as `notifier.telegram-bot-token`.
- [x] Read the numeric chat ID as above → `[notifier] chat_id`. The notifier owns this
      chat ID; a publisher says what happened, never where it goes.
      Done by 2026-10-09, when the dashboard's start and stop reached the platform chat —
      `docs/pi-history/ssh-and-sudo.md`.
- [x] BotFather → `/setprivacy` → **Enable**. Enabled is the wanted state — no group
      chat is planned (operator, 2026-10-10, #303). New bots start enabled; the status was not read back,
      and BotFather → `/setprivacy` → the bot prints it.
- [ ] No `/setcommands` — this bot is outbound only and never accepts input.
- [x] Verify without sending anything: `uv run platform-notifier check-config`. It
      prints the broker, the chat and the topic, and never the token. `install.sh` runs it
      under the production profile on every deploy, and the 2026-10-09 deploy of `df5adef`
      passed it.

