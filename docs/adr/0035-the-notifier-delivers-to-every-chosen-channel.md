# 35. The notifier delivers each alert to every channel `config.toml` chooses, Telegram the first

- **Status:** Proposed
- **Date:** 2026-12-21
- **Issue:** #738
- **Amends:** ADR 0002 D5, whose topic line and closing paragraph name the channel in the
  topic, and the topic names in ADR 0032 D2; both are rewritten in place by follow-up 3.

In the context of a notifier that delivers every platform alert to Telegram alone, facing
the operator's wish to say "use x or y or both" and not depend on Telegram, we decided for
a `Channel` port in `home_platform.notify` that each channel implements, a list of chosen
channels in `config.toml`, delivery to every chosen channel independently, and a
channel-neutral topic `home/notify/{service}`, and against a channel named in the topic,
the choice on the dashboard, a fallback chain, one unit per channel and a
multi-service library, to achieve alerts that still arrive when one channel is down and a
second channel that costs one adapter, accepting a terminal step to switch, a one-time
`config.toml` edit and a rename across four senders.

## Context

- **The sending side is channel-blind except for one name.** `Notification` is
  `severity`, `title`, `body`, `at`; the sentinel, metrics and updates publish it with
  `telegram_notification(SERVICE)`, and the UI through `BusNotifier`. Read in
  `bus/contracts.py`, `sentinel/service.py`, `metrics/forecast.py`, `updates/service.py`.
- **Telegram is built into the delivery side.** `NotifierService` takes a concrete
  `TelegramSender` (`notify/service.py`); `format.render` writes Telegram HTML clipped to
  4096 characters; `NotifierSettings` is a bot token and `[notifier] chat_id`; readiness
  is a `getMe` probe that ends the start with exit 1 when Telegram does not answer
  (`notify/__main__.py`).
- **ADR 0002 D5 put the channel in the topic on purpose**: "the last segment says the
  channel, which is what lets a second channel be added later". That makes the sender
  choose the channel. The operator now asks to choose it in one place, for all senders.
- **Alerts stay on the bus** (ADR 0033, D1): many senders, one receiver, no answer, and
  the notifier's persistent session holds an alert while it is down (ADR 0002, D6).
- **A missing searched credential does not stop a unit.** systemd.exec(5): when
  `LoadCredential=` names a valid credential identifier, "a missing credential is not
  considered fatal". `home_platform.secrets.read` already returns nothing for a missing
  optional credential, and the agent's LLM keys are declared `required=False` this way.
- **The notifier cannot be restarted from the dashboard.** Its registry row is
  `Control.WATCH`, and setting a credential is an attended `sudo` step (ADR 0024, D8).
- **The host firewall filters input only.** `deploy/nftables/nftables.conf` has an input
  chain with `policy drop` and no output chain, so HTTPS and SMTP submission leave freely.
- **No second channel is chosen.** The operator, 2026-12-20: "no i dont have antoher in
  mind right now, but that shoud not be a problem". So the port is checked on paper
  against two shapes, below, and no adapter beyond Telegram is built.

## Decision

### D1 — A channel is a `Channel` in `home_platform.notify`, and `TelegramChannel` is the first

```python
class Channel(Protocol):
    @property
    def name(self) -> ChannelName: ...
    async def send(self, service: str, notification: Notification, delivered: datetime) -> None: ...
    async def answered(self) -> Unanswered | None: ...
    async def close(self) -> None: ...
```

`send` raises `NotifyError` when the channel refused or never answered, after the
adapter's own retries. `answered` is today's probe: `None` when the channel answers, an
`Unanswered` with `lasting` set when asking again cannot help. `ChannelName` is a
`StrEnum` holding `telegram` today. `TelegramSender` becomes `TelegramChannel`, and
`NotifierService` takes a `tuple[Channel, ...]`. The sender-side `Notifier` port is
unchanged.

The port takes the `Notification`, not rendered text, because rendering differs by
channel (D4). Retries stay in the adapter, because what is worth retrying differs too.
Checked on paper against two other shapes:

| | Telegram | Push over HTTPS (ntfy) | Mail over SMTP submission |
|---|---|---|---|
| `send` | `POST sendMessage`, HTML | `POST /<topic>`, `X-Title`, `X-Priority` 1–5 | one message, subject and plain body |
| severity | a coloured marker | `X-Priority` 3, 4, 5 | a subject prefix |
| bound | 4096 characters | 4096 bytes, else an attachment | the contract's 3000 characters |
| `answered` | `POST getMe` | `GET /v1/health` | connect, `EHLO`, `AUTH`, `QUIT` |
| `lasting` | 4xx but 429 | 401, 403 | `5yz` replies; `4yz` are transient |
| credential | bot token | access token, `Bearer tk_…` | the submission password |
| non-secret | `chat_id` | server URL, topic | host, port, from, to |

Every member maps to all three without a Telegram term, and nothing in the table needs a
member the port lacks.

### D2 — `config.toml` chooses the channels, and the notifier reads the choice once at start

```toml
[notifier]
channels = ["telegram"]

[notifier.telegram]
chat_id = 123456789
```

`channels` is required, holds at least one `ChannelName`, and names none twice; there is
no default, so no notifier runs with a set nobody chose. Each chosen channel needs its
table, `[notifier.<name>]`, and its credentials (D5). A table for a channel not chosen is
allowed and ignored, so a channel can be switched off without deleting its settings.
`check-config` prints the chosen channels.

The notifier reads the choice at start and keeps it until it stops. Switching is an edit
of `config.toml` at the Pi's terminal and a restart. A new channel needs a credential
written with `sudo` at that terminal anyway (ADR 0024, D8), so the choice sits beside the
step it depends on.

### D3 — Every chosen channel gets every alert independently, and one down makes the notifier degraded

- **Delivery fans out.** Each alert goes to every chosen channel concurrently, and the
  delivery ends when each has delivered or raised. One channel's failure is logged with
  its name and never stops, delays past its own bound, or reroutes another's delivery.
- **The start needs one channel.** The notifier probes every chosen channel within the
  existing 60-second window. It is ready when at least one answers, and exits 1 for
  systemd to restart it when none does, as today with one.
- **Status follows the channels.** A channel is down after a failed probe or send, and up
  after a successful one. The notifier announces `online` when every chosen channel is up,
  and `degraded` with the down channels and their reasons in `detail` otherwise.
- **A down channel is probed again every 60 seconds** until it answers, so the status
  does not wait for the next alert to recover.
- **The notifier tells the operator about its own channels.** When a channel goes down,
  and again when it comes back, it sends one `Notification` from `notifier` to the
  channels still up; it repeats neither.

### D4 — Each channel renders and bounds a `Notification` itself

The adapter owns markup, escaping, the length limit and the truncation marker:
Telegram's HTML and 4096 characters move from `notify/format.py` into the Telegram
adapter. What every channel shares stays in `notify/format.py` as plain-text helpers:
the "raised at" time, which names the day when it is not the delivery day (ADR 0002,
D6), and the severity's wording. The contract's own bounds, 200 for the title and 3000
for the body, are unchanged.

### D5 — Each channel's credentials are systemd credentials of the notifier, required only when it is chosen

A channel's secret is named `<channel>-<name>` in the unit and `notifier.<channel>-<name>`
in `/etc/credstore/`. The registry declares every shipped channel's credentials with
`required=False`, and `platform-notifier.service` names each in a `LoadCredential=` line.
`notifier_settings` raises `NotifyError`, naming the credential, when a chosen channel's
credential is missing. The Telegram token keeps its store name,
`notifier.telegram-bot-token`; its in-unit name becomes `telegram-bot-token`, and its
development key `NOTIFIER_TELEGRAM_BOT_TOKEN`.

Everything else in ADR 0024 holds: one module reads credentials, none is logged, and the
UI shows the declared names only.

### D6 — The alert topic is `home/notify/{service}`, and the contract, the ACL and the senders move in one change

The contract becomes `NOTIFICATION`, `notification(service)` and `NOTIFICATIONS`. A
sender's grant becomes `topic write home/notify/<bus>`, and the notifier's
`topic read home/notify/+`. The senders' calls are renamed in the same pull request, and
it ships in one promotion, since a sender on the old topic is refused by the new ACL.

A topic that names a channel would lie once alerts reach more than one, which is ADR
0002 D5's own reason for naming the channel, now pointing the other way.

### D7 — Every channel sends and probes outward, and never listens

A channel opens outbound connections only: HTTPS for Telegram and push services, SMTP
submission for mail. It runs no webhook, binds no port, and polls for no reply. A channel
that needs an inbound path is not a notifier channel; a conversation with the operator is
the briefing agent's `Conversation` (architecture rule 4).

## Rejected alternatives

| Option | Why not | Reopens if |
|---|---|---|
| The channel in the topic, as ADR 0002 D5 planned | each sender would have to know the channels, and the operator chooses once for all | a single alert must reach one channel only, which would then be routing in `config.toml`, not in the topic |
| Keep `home/notify/{service}/telegram` and deliver anywhere | the topic would name a channel the alert may not use | never |
| `home/notify/{service}/alert`, keeping four segments | there is no second kind of message under `home/notify/` to tell apart | a second kind appears there |
| The choice on `/config/notifications` | a new channel needs a `sudo` credential step at the terminal anyway; the notifier would read the UI's state and reload at runtime | the operator wants to switch between channels already set up, from the phone |
| Reload the choice while running | a restart is seconds and needs no reload path | the choice moves to the dashboard |
| A fallback chain: the second channel only when the first fails | "or both" was asked; a fallback hides that the first channel is down | a paid channel, such as SMS, should fire only when the free ones fail |
| Route by severity per channel | not asked; it is a mute rule, #564's subject | the operator asks for it |
| One shared renderer with a dialect per channel | HTML, Markdown in bytes and a mail subject share too little | a third channel shares a markup with one already built |
| One notifier unit per channel | three accounts, three sessions and three units for a loop that is cheap in one process | a channel needs a package or privilege the others must not share |
| A multi-service library, such as Apprise | a broad dependency under kit ADR 0009 that would set the port's shape for us | the operator wants many channels at once |

## Consequences

- **Good:** with a second channel chosen, alerts still arrive when Telegram is down,
  blocked or its bot revoked, and the notifier says which channel failed.
- **Good:** a second channel is one adapter, one registry credential, one `config.toml`
  table and one `LoadCredential=` line; senders and the bus do not change.
- **Good:** the status shows a down channel as `degraded` on the dashboard, where today a
  failing send after the start leaves the notifier `online`.
- **Bad:** switching channels needs the Pi's terminal and a restart.
- **Bad:** the promotion that ships D2 needs `[notifier] chat_id` moved to
  `[notifier.telegram]` in the Pi's `config.toml`, a manual step.
- **Bad:** a slow channel holds the next alert for the others up to its own bound,
  about 50 seconds for Telegram's settings today.
- **Bad:** with the bot token optional in the registry, `secrets required` no longer
  lists it; the notifier's start is what refuses a missing one.
- **Bad:** the topic rename touches four senders, the ACL, two ADRs and many tests, and
  an alert queued under the old topic during that one promotion can be lost.

## Confirmation

- D1: `NotifierService` takes `tuple[Channel, ...]`, and mypy holds every adapter to the
  port; a test delivers through a fake channel.
- D2: tests refuse a missing, empty or repeated `channels`, an unknown name, and a chosen
  channel without its table; `config.example.toml` shows both tables.
- D3: tests with two fake channels: one raising leaves the other delivered, the status
  turns `degraded` with its name and back, and one alert about it reaches the other.
- D4: the Telegram adapter's tests hold the 4096 bound; `notify/format.py` holds no
  markup.
- D5: `tests/test_install_script.py` holds the unit's `LoadCredential=` lines to the
  registry; a test refuses a chosen channel whose credential is missing.
- D6: `tests/test_broker_acl.py` and `deploy/mosquitto/acl` name `home/notify/+`; no
  `telegram` remains in `bus/contracts.py`.
- D7: architecture rule 4 in `CLAUDE.md` names the notifier's channels as outbound.

## Follow-ups

1. `refactor:` a `Channel` port with `TelegramChannel` as its adapter, and rendering moved
   into it, with no change in behaviour (D1, D4).
2. `feat:` `[notifier] channels` and per-channel tables, fan-out delivery, per-channel
   readiness, the `degraded` status and the self-report, the credential renamed, and rule
   4 worded for channels (D2, D3, D5, D7).
3. `refactor:` the topic `home/notify/{service}` across the contract, the ACL, the
   senders, the docs, ADR 0002 D5 and ADR 0032 D2, shipped in one promotion (D6).

## Sources

Read on 2026-12-21.

- systemd, [systemd.exec(5), *Credentials*](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html).
- ntfy, [Publishing](https://docs.ntfy.sh/publish/) and [Configuration](https://docs.ntfy.sh/config/).
- J. Klensin, [RFC 5321, §4.2.1 Reply code severities](https://www.rfc-editor.org/rfc/rfc5321#section-4.2.1), 2008.
- R. Gellens, J. Klensin, [RFC 6409, Message Submission for Mail](https://www.rfc-editor.org/rfc/rfc6409), 2011.
