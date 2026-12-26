# Architecture

## The platform

`home_monitoring` is a home-monitoring core that runs alone, and add-ons that extend it
only when they are turned on. → ADR 0040.

- **Core** — `home_platform`, in `src/`, the root distribution `home-monitoring`. It
  holds the bus and the broker accounts, the sensor readings and their alerts, host
  metrics, the journal and the boot ledger, update checks, sleep and Wi-Fi recovery, the
  notifier and the UI. It also holds the plumbing every unit uses: profile,
  capabilities, secrets, the registry and validation. It imports no add-on.
- **Add-ons** — uv workspace members under `addons/<name>/`, each its own distribution.
  A **service add-on** has units of its own: `briefing`, the daily briefing agent in
  `briefing_agent`. A **library add-on** has none and runs inside the units of the
  add-ons that declare it: `llm`, the model router in `home_llm`, and `giveaways`, the
  giveaway-mail triage in `giveaway_agent`. An add-on imports core and the library
  add-ons it declares, and never another service add-on.

**The registry is core's rows plus the manifest of each enabled add-on.**
`home_platform.registry` declares core's units. Each add-on exposes one `Addon` in the
`home_monitoring.addons` entry point group, naming its units with their users,
credentials and bus accounts, and `home_platform.addons` adds those of every add-on
`[addons] enabled` names (ADR 0040, D4 and D5). The dashboard shows each unit's systemd
and bus state side by side, and its start, stop and restart buttons are audited and run
under the grant in `deploy/polkit/` and each enabled add-on's own rule
(`docs/SECURITY.md`, *The polkit grant*). → ADR 0010, #7.

**Each part validates only the tables it owns.** Core owns `[addons]`, `[broker]`,
`[notifier]`, `[readings]` and `[sleep]`. An add-on owns the top-level table named after
it and every table under it, such as `[briefing.telegram]`, and `check-config` refuses a
table no part owns. Core reads no add-on's table: what the Pi stays awake for is core's
`[sleep] awake_at`, which the briefing add-on checks its own `send_at` against (ADR 0040,
D7 and D8).

*The problem this shape solves* through *LLM routing* describe the briefing add-on and
the `llm` add-on it calls. *Storage* and *Deployment* cover core and every add-on. The
briefing agent's ports are what let service health reach the briefing later without
core knowing about the agent: a new source is an adapter, and adding one changes no
stage of the pipeline.

## The problem this shape solves

You asked for four things today (mail → tasks, briefing, weather, reply drafts),
named two you want later (knowledge integration, server monitoring), and said the
LLM choice must be a config switch rather than a rewrite. Those future items are
what determine the shape now. A design that hardcodes "read Gmail, write Telegram"
makes each of them a rewrite; a design built on ports makes each of them one new
class and one config block.

Three abstractions carry that weight:

- **`Signal`** — the universal input. Email, calendar events, and later Pi health
  alerts all normalise to it. Server monitoring becomes a new `SignalSource`.
- **`LLMProvider` + router** — provider-agnostic inference with per-task routing
  and usage-based fallback. Swapping Claude for Gemini for a local model is config.
- **`KnowledgeStore`** — defined in P0, implemented as a no-op, so retrieval can be
  wired into the drafting step later without touching the pipeline.

## Language and runtime

Python 3.12 with `uv`, the same choice `RasperyPi/radio-listener` and
`RasperyPi/climber-comb-scrapper` made — read as prior art, not depended on. The
mail, calendar, and LLM SDKs are all
Python-first, and the pipeline is I/O-bound rather than CPU-bound, so a single
asyncio process handles the whole workload comfortably on a Pi.

## Ports

Everything external to the briefing agent sits behind a `typing.Protocol` in
`briefing_agent/ports/`. Adapters in `briefing_agent/adapters/` implement them. The pipeline imports only ports. `LLMProvider` is the
exception: the port, the router and every adapter are the library add-on `home_llm`
in `addons/llm/`, beside the agents rather than inside one (ADR 0020, D1; ADR 0040,
D2).

| Port | Method surface | Adapters at P5 | Later |
|---|---|---|---|
| `SignalSource` | `fetch(since) -> list[Signal]` | `GmailSource`, `GraphMailSource`, `GoogleCalendarSource` | a service-status source (Pi health) |
| `TaskStore` | `create`, `list`, `update`, `complete`, `find_by_source_ref` | `SqliteTaskStore` | your system — see TASK_MODEL.md |
| `LLMProvider` — in `home_llm` | `complete(messages, schema) -> LLMResult`, `estimate_cost` | `AnthropicProvider`, `GeminiProvider`, `SelfHostedProvider` — one OpenAI-shaped adapter for a self-hosted model | anything with an HTTP API |
| `MailWriter` | `create_draft`, `send_draft` | `GmailWriter`, `GraphMailWriter` | |
| `WeatherProvider` | `forecast(lat, lon) -> Forecast` | `OpenMeteoProvider` | |
| `Notifier` | `send(message, buttons)` | `TelegramNotifier` | `BusNotifier` (publish to the platform notifier) |
| `Channel` — in `home_platform.notify` | `send(service, notification, delivered)`, `answered()`, `close()` | `TelegramChannel` | a push service, mail (ADR 0035) |
| `Conversation` | `poll() -> list[Command]`, `answer(...)` | `TelegramConversation` | |
| `KnowledgeStore` | `search(query) -> list[Chunk]` | `NullKnowledgeStore` | `SqliteVecStore` |

In code today are `Conversation` and `WeatherProvider` alone, the two the MVP runs. Every
other port here is the design its phase in `docs/ROADMAP.md` builds; git keeps P0's
(#965).

`Notifier` and `Conversation` are separate on purpose, and the split has already paid
off: `platform-notifier` is an outbound-only notifier that owns the credentials and
destination of every channel `[notifier] channels` chooses, and `BusNotifier` publishes to
it on `home/notify/{service}`, a topic naming no channel, without knowing where the message
lands. If the agent's alerts should go out that way too, it swaps its
`Notifier` adapter and nothing else moves — only `Conversation` needs a direct bot
connection, because only inbound needs one.

## Domain model

```
Signal
  id, source, kind          # mail | calendar | alert | ...
  received_at, subject, body_text
  participants[]            # normalised addresses
  thread_ref                # provider thread/conversation id
  raw_ref                   # provider message id, for fetch-on-demand
  importance, urgency       # filled by triage, 0-100
  actionable: bool

Task
  id, title, notes
  due_at, priority, project, tags[]
  status                    # open | done | snoozed | dropped
  source_ref                # -> Signal.id, so a task traces back to its mail

DraftReply
  id, thread_ref, to[], cc[]
  subject, body
  style_used
  state                     # pending | approved | sent | discarded
  provider_draft_id         # id in Gmail/Outlook drafts

Briefing
  date, weather, calendar_items[], top_tasks[],
  deadlines[], waiting_on[], pending_drafts[]
```

`Task.source_ref` is what makes `/why <task>` answerable: every task points at the
signal that produced it.

## The daily pipeline

Nine stages, each a pure-ish function over the previous stage's output. Runs at
`briefing.send_at`, and on demand via `/briefing`.

1. **Collect** — every enabled `SignalSource.fetch()` runs concurrently. Gmail uses
   `historyId`, Graph uses `deltaLink`, so each run pulls only what changed.
2. **Normalise** — provider payloads → `Signal`. Deduplicate across accounts
   (the same thread often lands in both inboxes), group by `thread_ref`.
3. **Triage** — rules first: sender allow/blocklists, `List-Unsubscribe` header
   present → drop. Only survivors reach the LLM, which scores importance and
   urgency and sets `actionable`. This is the `triage` task class and the bulk of
   the token volume; it runs on the cheapest available provider.
4. **Extract** — for actionable signals, pull `Task` candidates as structured JSON:
   title, due date, priority.
5. **Reconcile** — match candidates against existing open tasks by `source_ref` and
   fuzzy title. Never create a second task for a thread that already has one.
6. **Draft** — for signals needing a reply, generate a `DraftReply` using the
   matching style card. Recipients are taken from the thread, never from the model.
7. **Compose** — assemble the `Briefing`: weather, calendar, top tasks by deadline,
   waiting-on nudges, drafts awaiting review.
8. **Deliver** — one Telegram message with inline buttons. Drafts are written into
   the Gmail/Outlook drafts folder in the same step.
9. **Record** — append to the audit log, update usage counters, advance sync cursors.

A stage failure degrades rather than aborts: if the LLM is unreachable, triage
falls back to rules-only and the briefing still ships with weather, calendar, and
existing tasks, flagged as degraded.

## The two-way loop

One process, one asyncio event loop, two concurrent tasks:

- **A scheduler** fires the pipeline at the configured time.
- **Telegram long-poll** consumes updates continuously.

Long-polling matters beyond convenience: it means no inbound port, no webhook, no
TLS certificate, no reverse proxy, and nothing new exposed on the Pi.

Commands and callbacks:

| Input | Effect |
|---|---|
| `/briefing` | Re-run the pipeline now |
| `/tasks [project]` | List open tasks, each with done/snooze buttons |
| `/why <task-id>` | Show the source mail that produced the task |
| `/snooze <task-id> <duration>` | Defer |
| Draft → *Edit* | Bot asks for replacement text, updates the mailbox draft |
| Draft → *Send* | Runs the send gate (see SECURITY.md), then sends |
| Draft → *Discard* | Deletes the mailbox draft |

Every update is checked against `[briefing.telegram] chat_id` before parsing. Anything else is
dropped without processing.

## LLM routing

Your requirement was: local, Gemini, or Claude, switchable by config, possibly
several in play depending on usage limits. The router implements exactly that, and it
is a library add-on: `LLMRouter` and every adapter live in `home_llm`, in
`addons/llm/` (ADR 0020, D1; ADR 0040, D2).

```
LLMRouter.complete(task="draft", instructions, material, schema)
  → read config [[briefing.llm.route]] where task == "draft"
  → raise PayloadRefused if the material is over MAX_MATERIAL_CHARS
  → for each provider in order:
      skip if the entry has no configured provider
      raise PayloadRefused if the route's payload is not allowed on the entry's terms
      skip if circuit breaker open (3 consecutive failures → 15 min)
      skip if the entry's provider quota is spent (until the provider's reset)
      skip if daily budget spent (counters in SQLite)
      try:
        on a spent provider quota mark the entry, continue
        on an answer refused or cut short record tokens + cost, count a failure, continue
        on any other provider error count a failure, continue
        on an answer that is no JSON object or breaks the schema
          record tokens + cost, count a failure, raise SchemaViolation
        on success record tokens + cost, return
  → all exhausted → raise DegradedMode, pipeline continues without this stage
```

Budgets are per provider per local day, expressed as either euros or request
count. Cost estimation uses current published rates — Haiku 4.5 at $1/$5 per
million input/output tokens, Sonnet 5 at $2/$10, a self-hosted model at zero.

A budget is checked before a call and never during one, so one call's size limits bound
what it can cost. Every hosted request carries `MAX_OUTPUT_TOKENS` (16,000, thinking
included) in `home_llm.port`, as `max_tokens` to Anthropic and
`maxOutputTokens` to Gemini. The untrusted material of one call is at most
`MAX_MATERIAL_CHARS` (40,000 characters) in `home_llm.fence`, each item and all
of them together, and more is refused before dispatch, never truncated. That is about
10k tokens of ordinary text, and at most 160k tokens, since no tokenizer spends more
than one token per UTF-8 byte. The limit is an assumption until a stage measures what it
sends: it allows about seven times the ~1.5k tokens a mail the volume estimate below
implies. The worst case of one call, with the instructions on top:

| Model | Input / output per Mtok | Worst case of one call |
|---|---|---|
| `claude-haiku-4-5` | $1 / $5 | $0.24 |
| `claude-sonnet-5` | $2 / $10 | $0.48 |
| `gemini-flash-latest` | $1.50 / $7.50 | $0.36 |
| `gemini-pro-latest` | $2 / $12 | $0.51 |

A self-hosted model is a named `[briefing.llm.endpoint.<name>]` with a `base_url` and a
`timeout_seconds`, and a route entry `<name>:<model>`. `SelfHostedProvider` speaks
`/v1/chat/completions`, which `llama-server` and Ollama both serve, so a model on this
Pi and one on another host over the tailnet differ by the URL alone. → ADR 0020, D5.

Rough daily volume at ~60 mails: triage ~90k input tokens, extraction and drafting
~25k combined. On Haiku-for-triage plus Sonnet-for-drafting that is a few cents a
day. Routing triage to a model on this Pi would drop it further, and the ~30–60s per
generation assumed here is an estimate ADR 0020 D6 argues against on this board — no
model runs here until one has been timed on it, prefill included. Hence the route
ordering being config, not code.

**The model never receives a tool.** Every call returns structured JSON validated
against a schema; the code performs all actions. There is no path from model output
to an executed side effect that does not pass through Python you wrote.

## Storage

SQLite, WAL mode, `synchronous=NORMAL`. Each file sits in `layout(profile).state(unit)` for
the unit that writes it. In production that is `/var/lib/<unit>/`, the unit's own
`StateDirectory=` (ADR 0024, D5). In development every unit shares one directory under your own
user account, since on a macOS or Linux development machine `/var` is either wrong or
unwritable. See the profile section of the README.

| File | Directory | Read as well by | What |
|---|---|---|---|
| `state.db` | `briefing-agent` | — | the tables below, from P1 on; the MVP opens no database (#965) |
| `platform-audit.db` | `platform-ui` | — | `home_platform.audit`, the append-only record of UI requests and their outcomes |
| `notification-rules.json` | `platform-ui` | `platform-sentinel` | the alert rules the dashboard edits |
| `sleep-schedule.json` | `platform-ui` | `pi-sleep` | the sleep window the dashboard edits |
| `sentinel-cursor.json`, `sentinel-boot.json` | `platform-sentinel` | — | where the sentinel's journal reading stopped |
| `updates-sent.json` | `platform-updates` | — | the reasons the last updates alert carried and when it went out (ADR 0013, D1) |
| `metrics.db` | `platform-metrics` | `platform-ui` | `home_platform.metrics`, the host's health a minute at a time, kept 90 days (ADR 0021, D1; built under #459) |

A reader is in the writer's group, through `SupplementaryGroups=`. The directory is `0750`
and each file is `0644`, so the reader can read the file but cannot write it. Because the
reader may not write, it cannot create `metrics.db`'s `-shm`. So the sampler holds a connection
open while it runs, and the `-wal` and `-shm` files stay in place. When there is no `-wal`
file, the writer is not running and the dashboard opens the file `immutable=1`.

State is deliberately **not** under `/var/log`: state belongs in `/var/lib`, and the
platform writes no file under `/var/log` at all. What is volatile on the Pi is the journal, `Storage=volatile` from the vendor's journald drop-in, and
`journal-archive.service` keeps its history under `/var/lib/home-platform-journal/`, where
`journal-snapshot.service` also copies the running boot every four hours (ADR 0011).

**The boot ledger is a fourth file, and deliberately not in that directory.**
`boot-ledger.json` sits in `layout(profile).journal`, beside the per-boot directories it
describes rather than beside `state.db` (ADR 0022, D8). Both its writers are the two
journal units, which run as `journal-archive`, and each `layout(profile).state(unit)`
belongs to its own unit's user at `0750`, so they may enter none of them. Writing it there
would mean widening a unit's state directory; the journal directory is
`journal-archive:systemd-journal 2750`, which both writers already own (ADR 0011, D6). It is JSON and not SQLite — a pydantic model with
`extra="forbid"`, staged, fsynced and renamed at `0640`, the shape `sleep-schedule.json` and
`sentinel-cursor.json` already have. A writer that finds it not UTF-8, not JSON or refused
by the model moves it aside as `boot-ledger.json.unreadable-<UTC time>`, never deleting
it, logs an error and starts a new ledger; one it cannot open at all is left in place
(#712). One row per boot carries that boot's reason and the
evidence it was resolved from, and `KEPT_BOOTS = 64` of them are kept against the archive's
14 boots of logs, so a reason outlives the logs it describes. `home_platform.boots` is the
module: `ledger.py` for the file, `evidence.py` for what a boot's journal says,
`recorder.py` for the writes.

In production every unit renders structlog JSON to stderr and systemd files it in the
journal, so `journalctl -u` is how production logs are read (ADR 0001, D9). Each
production line is prefixed `<N>` with the
syslog priority of its structlog level, because systemd takes a captured stream's priority
from `SyslogLevel=` — `info` by default, whatever the level was — and strips that prefix in
favour of it. Without it `journalctl -p` and the UI's level filter see nothing but `info`
(#254). Development logs render to the console, unprefixed, and are not written to a file
at all.

Tables in `state.db`: `signals` (metadata and dedup keys, not full bodies), `tasks`,
`drafts`, `waiting_on`, `sync_cursors`, `oauth_tokens`, `llm_usage`,
`audit_log`.

Write volume is measured, not guessed (ADR 0021, *Context*). `state.db` takes a few hundred
small rows a day. `metrics.db` takes 1,440, committed fifteen to a transaction — 96 commits
and about 1.5 MB a day at the filesystem (ADR 0021, D4). The card already takes about
310 MB a day with nothing happening, so the platform's share is half a percent of a quiet
day and negligible for SD card wear.

## Deployment

The layout borrows the shape of `RasperyPi/deploy/systemd/` — copied by hand, not shared:
a `.service` file with a `__ROOT__` placeholder and an `install.sh` that substitutes the
real path, runs `uv sync`, and enables the unit. Every unit carries
`Environment=HOME_PLATFORM_PROFILE=production`, and `install.sh` verifies that line is
present and validates the configuration under that profile before installing anything — so
the pre-install check exercises the same paths the running unit will. `install.sh` syncs
core and the add-ons `[addons] enabled` names, and stages each enabled add-on's unit files
from its `deploy/systemd/` beside core's (ADR 0040, D5). With the briefing add-on enabled,
six long-running services, `briefing-agent.service`, `platform-ui.service`, `platform-notifier.service`,
`platform-sentinel.service`, `platform-metrics.service` and `platform-readings.service`, all
`After=network-online.target` and all `Type=notify`: the agent sends `READY=1` once
Telegram answers, the UI once it listens, the notifier once the broker has accepted it and
Telegram answers, the sentinel once the broker has accepted it and `journalctl` has
started, and the metrics sampler and the readings watch once the broker has accepted them, through
`home_platform.readiness`, and `install.sh`'s `systemctl restart` waits for it rather than
sampling `is-active` (ADR 0001 D6). The notifier is the only consumer of `home/notify/+`,
so until it ran nothing published there reached anyone. `pi-sleep.service` is the seventh
`Type=notify` unit, needing no bus and ordered after no clock target, since its own clock
gate keeps it off an unset clock (ADR 0008 D8): a loop as `pi-sleep` that
ticks every minute, which its unit hands the RTC alarm and polkit lets halt the board (ADR
0008 D2, ADR 0038 D2). Then three oneshots fired by timers: `pi-wifi.service`,
every five minutes by `pi-wifi.timer` and as `pi-wifi`, which polkit
lets bring a NetworkManager connection up and nothing else (ADR 0038 D1) — it re-activates
a Wi-Fi NetworkManager gave up on after a failed handshake (#545) — and
`platform-updates.service`, once a day by `platform-updates.timer` and as `platform-updates` — the
update check ADR 0013 D1 decided, which reads what the host still has to install and
publishes a retained status plus a Telegram alert when what is due changes, and once a
week while it stays due. Its timer is `Persistent=true`, because a day the Pi spends
powered off is a day the check would otherwise skip in silence, which is the failure ADR
0013 was written about. Another unit, `journal-archive.service`, is a oneshot that does
most of its work in `ExecStop=`. It copies the volatile journal into
`/var/lib/home-platform-journal/<boot-id>/` at every orderly shutdown (ADR 0011).
`journal-snapshot.service`, every four hours by `journal-snapshot.timer`, copies the running boot's journal into that same directory, so a boot cut
at the wall or by a crash keeps everything up to its last snapshot. It shares one lock
with the archive and is ordered `After=journal-archive.service`, so at shutdown it stops
first and the archive replaces its copy (ADR 0011, D8). All of them are grouped by
`home-monitoring.target`, which is the unit `install.sh` enables into `multi-user.target`
— ADR 0001 D3. Each is `PartOf=` the target, so one `systemctl stop` on it takes the stack
down. The exception is `journal-archive.service`: a stop of the target would archive at
that moment, and the real shutdown after it would then archive nothing.
`platform-notifier.service`, `platform-sentinel.service`, `platform-metrics.service` and
`platform-readings.service` order themselves `After=mosquitto.service`; when the MQTT signal source lands, the agent
will too.

**The boot ledger is written by the journal unit that already runs at the two moments**,
so ADR 0022 shipped no new unit, no sudoers line and no manual step.
`journal-archive.service` writes at both ends: its `ExecStart=` resolves the previous
boot's reason while that boot's own clock evidence is still readable and opens a row for
this one. Its `ExecStop=` appends the shutdown record as its own first line, has root sync
and rotate the journal, then copies and marks the row archived once the copy is done — so an archive that fails reads as "orderly, logs
lost" rather than as a power cut. `pi-sleep.service` writes the third record, the halt
intent with its wake time, immediately before it calls `halt`, which is what tells a
scheduled halt from an orderly one. It writes it to `halt-intent.json` in its own state
directory, never to the ledger, and withdraws it on a tick that stays up; the next boot's
ledger write attaches it to the row of the boot it names. → ADR 0038 D3. No ledger write
may block a shutdown or a halt: each logs and returns, and the boot-side one is
`ExecStart=-`. → ADR 0022, D2 and D3.

**A hung unit is restarted, and a looping one stops.** The five long-running units carry
`WatchdogSec=`, longer than their `TimeoutStartSec=90` because systemd may count from the
start. Each sends `WATCHDOG=1` through `home_platform.readiness.Keepalive`, which reads the
interval from `WATCHDOG_USEC` and sends at most once per half of it, from the loop that proves
the unit does its job. For the agent that is each finished Telegram poll, for the UI uvicorn's
own tick, and for the notifier its bus loop being alive, connected or retrying, since a broker
outage is not the notifier's to fix. For the sentinel it is its 30-second tick, and for the
metrics sampler its one-minute sample. In the four units on the bus, the beat holds only while
the bus loop runs, and the unit exits 1 when that loop ends on anything but a broker error, so
`Restart=on-failure` brings it back — `watched` and `supervised` in `home_platform.runtime`.
→ #631. A
`journalctl` child that wedges without exiting is indistinguishable from a quiet journal, and
is not caught. `StartLimitIntervalSec=300` and `StartLimitBurst=5` end a crash loop in `failed`
instead of a restart every ten seconds for as long as the Pi is up. → #449.

**`pi-sleep.service` takes `reenable` and `restart` and no other verb.** A restart inside
an open window halts the board through the enactor's own checks, so `install.sh` restarts
it after every other unit, and `tests/test_install_allowlist.py` refuses any other
`systemctl` verb that names it (ADR 0008 D9). `install.sh` refuses a `pi-sleep.service`
that runs as anyone but `pi-sleep`.

**A timer is what gets enabled, and the unit it fires is not.** `pi-wifi.service` carries
no `[Install]` section and appears in no `systemctl` verb of the sudoers allowlist: a
by-hand start would only re-activate a connection, but one rule for timer-triggered units
is the point.
`platform-updates.service` is the same shape for a milder reason — there is nothing
dangerous about running the check by hand, and keeping one rule for timer-triggered units
is worth more than the convenience. It is not the same privilege, though: it runs as
`platform-updates`, because every reading it takes is one that account may take — the apt
lists, `/var/log/apt/history.log`, `/var/run/reboot-required` and
`/proc/device-tree/chosen/bootloader`, which is where `rpi-eeprom-update` reads the
running bootloader's timestamp without opening `/dev/vcio`. `install.sh` demands that
`User=` line the way it demands `pi-sleep.service`'s. Its `ReadWritePaths=` is empty
rather than absent, and its one write is `StateDirectory=platform-updates`, where it
records the last alert it sent (ADR 0013 D1). That directory exists only after the timer's
first run, which `scripts/pi_preflight.py` check 5 allows for.

`platform-ui.service` is confined the way ADR 0001 D10 says — `NoNewPrivileges=`,
`ProtectSystem=strict`, `ProtectHome=`, `PrivateTmp=`, an empty `CapabilityBoundingSet=`
and `StateDirectory=platform-ui`, which systemd makes writable under
`ProtectSystem=strict` and nothing else. `briefing-agent.service` carries the same five
settings under #158, with `StateDirectory=briefing-agent`, and so do the sentinel and the
sampler. Each unit that keeps state has its own `StateDirectory=` with
`StateDirectoryMode=0750`, and its `ReadWritePaths=` is empty but for `pi-sleep`'s
alarm. Every one of them logs to the journal and opens no log file. Each also carries the
broker's sandbox, but what it refuses. → `docs/SECURITY.md`, *systemd sandboxing*.
`pi-sleep.service` carries the same five and `StateDirectory=pi-sleep`; it calls `halt`
through logind over D-Bus, which needs no writable path. Its one `ReadWritePaths=` entry
is the RTC alarm, which `ProtectKernelTunables=` would otherwise make read-only, and two
`ExecStartPre=+` lines make that alarm group `pi-sleep`, mode `0664`, on every start.

**Every long-running unit and every timer-fired unit but the journal's runs as its own
`nologin` system user, and that user's own group is its primary group.** Core's users are
`platform-ui`, `platform-notifier`, `platform-sentinel`, `platform-metrics`,
`platform-readings`, `platform-updates`, `pi-wifi` and `pi-sleep`, and the briefing add-on's
is `briefing`. A process
can read another's `/proc/<pid>/environ` only when it runs as the same user, and a state
directory can be entered only by its owner and its group, so a compromised UI no longer reads
the agent's environment or its state directory (ADR 0024, D5). `home_platform.registry` for core, and
each add-on's manifest for its own, declares each unit's `user`, whether it has `state`, and
the `groups` it joins.
`tests/test_unit_users.py` holds every unit file equal to that declaration.

**The checkout belongs to group `home-platform`, and every unit user is a member of it.**
`/srv/home_monitoring`, `config.toml` and `/opt/uv/python` are `750` or `g+r`, with group
`home-platform`, so every unit can enter its `WorkingDirectory=` and exec its interpreter. The
group gives access to the code and to nothing else. No unit runs as root or with
`Group=home-platform`; each reaches the checkout through its user's membership.
`pi-sleep.service` also joins `platform-ui` to read the sleep schedule, and
`journal-archive.service` joins `pi-sleep` to read the halt intent. → #258, ADR 0038 D3,
ADR 0011 D6.

**Four units read the journal: the UI, the sentinel and the two journal units, and no
others.** The UI's log view runs
`journalctl` as a subprocess — never a shell — for the platform units only:
`home_platform.journal.records.units()` is the shipped `.service` units of core and every
installed add-on, and they are held equal to the files in `deploy/systemd/` by a test. The units go to
`journalctl` as the field matches systemd 257's `-u` expands to, written as four groups
by field, never as `-u`: the same records, and a search over the archive scans them in
0.65 s instead of 0.83 s (#843). A page
read covers this boot and every earlier boot in the archive, passed as `--file=`; the running
boot's own snapshot is left out, because the runtime journal already holds it (ADR 0011, D7).
The live tail follows this boot alone, because nothing else is still being written. A
search in the filter bar is `--grep=` on `MESSAGE`, as literal text and ignoring case, so the
page, the paging and the tail all narrow to it; it is in `Filter.query()` like every other
filter, because a reconnect has only the URL (below). → #448. The
spawning, batching and teardown of a live follow are `home_platform.journal.follow`, which both
units use; what each one asks for differs and is its own `flags()`. No unit user is in
`systemd-journal`, so `platform-ui.service`, `platform-sentinel.service` and the two journal
units each list it in `SupplementaryGroups=` and no other unit does — a test asserts that
those four are the only units that join it. → ADR 0015 D1 and D6. Records are projected
on the Pi to cursor, timestamp, unit, priority and message (ADR 0005 D3), streamed over
SSE with the last cursor of each batch as the event id (D4), paged backwards with
`--reverse --after-cursor`, and capped at 2000 rendered rows by the SvelteKit page
`frontend/src/routes/logs/+page.svelte`, which drops the oldest rows past the cap (D2).
A batch closes at 500 records or 250 ms, whichever comes first: sending each record as it
arrived made ~70 swaps a second at 2000 records/s, and a throttled phone fell seconds
behind on the swaps' fixed cost rather than on the rows. The page keeps the last cursor it
received and rebuilds the stream's URL with it as `after` on every reconnect, because
`tailscale serve` answers a stopped backend with `HTTP/2 502` (measured 2026-10-06). That
closes the `EventSource`, a new one starts without `Last-Event-ID`, and the URL is all it
has, so the URL has to be current. ADR 0005 D4 measured resume over `ssh -L`, where the
refused connection keeps the browser's own reconnect, and so did not meet this. The filters
sit above the table and live in the page's query string, so a filtered view is a link;
clicking a row's time asks `/api/logs/around` for the window around it. Reading the journal
is `Capability.SYSTEMD`; in development the page says it is unavailable rather than showing
an empty log. → #61, #838.

**Those same two units are the boot ledger's only readers, and both only read it.** The UI
answers the boot rows at `/api/boots`, for the `/boots` page, the sentinel decides its one alert per boot, and
neither derives a reason: a row was resolved once, by the boot after the one it describes,
and is never recomputed. So pruning a boot's logs cannot change its reason — the row then
keeps the reason and loses its log link, and the page says the logs are gone. The one value
the section computes is the running boot's start: now minus the uptime once the clock is
synchronised, and "not known yet" before (ADR 0022, D2). A boot ended by a cut reads "up for
at least", from the latest of its clock anchor, its last snapshot and its last metrics
sample, and names which one dated its end (D5); a boot resolved from a snapshot says its
logs end there (D10). `/boots` shows one row per boot, each linked to `/logs` for its span,
and above them the archive's depth — how many earlier boots `journal.archived` counts, the
running one left out (ADR 0011, D7); a row whose logs were pruned is marked "logs gone", and
one that kept only its snapshot "snapshot only" (ADR 0022, D6). An absent
ledger and an unreadable one are different answers, and neither is a default: a missing file
reads as "no boot has been recorded yet", while one that is not JSON or is refused by the
model says it could not be read, through `validation.complaints` and never the raw
`ValidationError`. On a development profile the section says the archive is unavailable,
because the boot id and `journalctl` are `Capability.SYSTEMD` (ADR 0022, D9).

**The UI is one sidebar over Dashboard `/`, Logs `/logs`, Boots `/boots`, Monitor
`/monitor` and Settings, which is `/settings/power` and `/settings/notifications`.** The
sidebar is `frontend/src/routes/+layout.svelte`, the one place the list is kept, and an
entry is active on its own path and every path below it. `/` is the dashboard: the service status, tallied, and one card per service
that shows its name, its systemd state and its bus status as separate facts with its detail
line set apart; below it one row per registered unit with systemd's state and the bus's side
by side, its declared credential names in the unit's detail, and its controls, all live over
`/api/status/stream`. `/logs` is the log view above, in a box that fills the rest of the
window and scrolls inside itself while the page does not. ADR 0022 D6 gives the boots their
own page, `/boots`, and ADR 0026 D4 drops the readings from `/logs`. → #838.

**Settings are sections, and each section is its own page.** They are `/settings/power`,
the sleep window, and `/settings/notifications`, which holds *Level*, the journal priority at
or above which a Telegram message is sent, and *What may notify*, one switch per rule allowed
to send. Each page reads its section from `/api/settings/<section>` and saves it with a `POST`
there; a refusal is shown above that page's save and leaves the other section's file
untouched. The two notification groups are one form, because they are one stored decision. What the page stores is what `platform-sentinel` reads while it runs, within
half a minute of the save and without a restart — a missing file means on at `CRITICAL`, and
one that does not parse is logged at `error` and treated as missing, because a Pi that has
stopped pinging over a typo is the failure that page exists to prevent.
→ ADR 0015 D3; #313, #337, #311.

**`/monitor` reads the host, not the bus.** `home_platform.host` reads the SoC temperature,
`/proc/meminfo`, `/proc/loadavg`, `/proc/uptime`, the filesystem holding the state
directory, and two hwmon sensors found by name — `rpi_volt` for under-voltage now and
`pwmfan` for the fan — because the `hwmonN` numbering is not stable across boots. Every
reading is `Capability.PI_HARDWARE`, so a development page says each one is unavailable
rather than showing the laptop's numbers, and one reading that fails leaves the others
standing. It refreshes over `/api/monitor/stream` every five seconds, and each gauge with a
history draws its last 24 hours; `/monitor/<series>` draws the last 7 or 90 days from
`/api/monitor/<series>?days=`. A series is inline SVG with no charting library, one line per
unbroken run: a gap in the record is drawn as absence, the line breaking and the background
showing through, with the ledger's reason on hover and listed below the chart, never as a
filled block (ADR 0021, D5 and D8). Throttling since boot is
not shown: `vcgencmd get_throttled` needs `/dev/vcio`, which is group `video`, and giving
the UI that group grants it the firmware mailbox for one status flag. → #276.

**Three routes act, and two of them write a file.** `POST /api/units` starts, stops or
restarts a unit — `api.status.UnitRequest` checks the JSON against the registry, and
`home_platform.ui.control` writes the request into `home_platform.audit` **before** `systemctl --no-ask-password` runs, refuses
anything the unit's `Control` does not offer before `systemctl` sees it, and completes the row
with the exit status and the `ActiveState` read back; polkit is the second refusal behind it.
Each action is also one structlog line and one `Notification`. The dashboard offers the buttons
only to a viewer with a login, asks before a stop or a restart, answers with a toast and shows
no audit rows, and a restart of `platform-ui` is
`--no-block`, because a blocking one would kill the request that asked for it. → ADR 0010 D6,
D7. **Every acting route refuses a request another page sent**:
`identity.same_origin` reads the browser's `Sec-Fetch-Site`, because `tailscale serve` adds the
login header to a cross-site post exactly as to one from this page.

`POST /api/settings/power` and `POST /api/settings/notifications` are the two writers, and
the `GET` at each of those same two addresses answers what it stored, with `controls` true
only for a viewer with a valid `Tailscale-User-Login`. Each `POST` passes `api.common.guarded`,
which refuses it with 403 without that login, so a page opened without one renders read-only
and no write exists for it. Each body is JSON validated against the stored model itself —
`sleep.schedule.Schedule` or `notify.rules.Rules`, both `extra="forbid"` — so a field outside
the model is a refusal, not a field that gets ignored. On success the file is written and the
answer is the section as stored; on refusal it is a `Failure` at 422, worded by
`home_platform.validation.complaints`, so no `ValidationError` ever carries the submitted
values into the page. The sleep window's overlap with a
time in core's `[sleep] awake_at` is refused here **and again** in the enactor, which is the
copy that counts; the briefing agent's `check-config` requires its `send_at` in that list —
ADR 0008 D4. The notification rules are `home_platform.notify.rules`: a `Priority`
floor and the set of rules allowed to fire, stored by name under `layout(profile).state` as
`notification-rules.json`, where a missing or unparseable file means the working default
rather than silence. No bus topic is added by either: the broker dies with the host, so a
retained "sleeping until" message could not outlive the thing it explains, and the page
computes the next transition from the schedule file instead. → ADR 0008 D5 and D7.

**The SvelteKit pages read `/api/…`, and every answer there is a pydantic model with
`extra="forbid"`.** `home_platform.ui.api` holds one module per area — `status`, `logs`,
`monitor`, `settings`, `boots` — of module-level handlers that take their parts from the one
`Parts` on `app.state`. JSON: `GET /api/status`, `/api/logs`, `/api/logs/older`,
`/api/logs/around`, `/api/monitor`, `/api/monitor/{series}`, `/api/boots`, and `GET` and
`POST` at `/api/settings/power` and `/api/settings/notifications`; `POST /api/units` acts.
SSE: `/api/status/stream`, `/api/monitor/stream` and `/api/logs/stream`, whose event id is the
journald cursor, so `Last-Event-ID` resumes it. Instants are ISO 8601, durations seconds and
sizes bytes. Every `POST` passes `api.common.guarded` — 413, 415, 422 worded by
`complaints`, then 403 with the reason — and every failure is one `Failure(reason, acted)`:
`acted` is false when the audit could not record the request, so nothing ran, and true when
the action ran but its outcome row could not be written, which is still logged and announced.
The monitor computes the gauges once per tick, off the event loop, for every follower at once.
`build_app` only assembles the routes: the API's, the `/logs/around` redirect, and
`layout(profile).frontend` — `frontend/build` in the checkout — mounted at `/`, with
`_app/immutable/` cached for a year and everything else `no-cache`. Starlette renders no page.
The build prerenders one HTML file per page, the five series under `monitor/` and the two
settings sections under `settings/`, and a path with no file of its own is served from
`<path>.html`, so `/logs` is `logs.html` and `/settings/power` is `settings/power.html`. The
CSP hashes the boot script of every one of them. → ADR 41, D1; #837, #838, #839.

**`uv` is a build-time tool, and `ExecStart` is the entry point in `__ROOT__/.venv/bin/`.**
`install.sh` uses `uv` to sync the environment and to validate the configuration; the
running unit calls the entry point directly, so no unit user needs `uv`, a `$HOME` or a
package cache. **The deployment checkout therefore has to be readable by every unit
user**, which a checkout inside a login user's home is not — `install.sh` asks the kernel,
with `sudo -u <user> test` for each one, before it writes a unit that could only fail. → #86, and ADR 0004 D3 for the same question asked from the laptop.

**Node is a build-time tool too.** `install.sh` builds the frontend as the operator, with a
Node pinned by version and SHA-256 and unpacked into the operator's home, and moves the
result into `frontend/build` in the checkout only once the build succeeded. A unit reads
those built files and nothing of Node, `node_modules` or npm's cache. → ADR 0041, D2 and
D3; `docs/manual-steps/platform-ui.md`.

`install.sh` **provisions** rather than instructs: it creates the `home-platform` group and
every unit user that is absent, puts the checkout's group and mode where they can read it, and
creates the journal archive directory. systemd creates each state directory from the unit's
`StateDirectory=`. It never touches `/etc/credstore`, which only the
operator writes (ADR 0024, D8). It refuses exactly
one class of repair — widening a directory above the checkout, a home directory in
particular — and names the directory that blocks it instead. A first install is therefore
a clone plus one command, and `docs/manual-steps/` carries only what a script cannot do:
the first copy of the code, the credential that fetches it, and the values a person
decides. → #95.

**`platform-sentinel` is what makes the config page's notification rules act.** It follows
`journalctl --follow --output=json` for the **whole host** — no `-u` filter, because the
faults that mean the Pi is in trouble are written by the kernel and by daemons, not by the
platform's own units, which log at `error` at worst. It reads the level and the allowed rules
out of `notification-rules.json` after every batch and at least every 30 seconds, follows
`-p 0..<level>`, and restarts the `journalctl` child when the file changes, so a save on
`/settings/notifications` takes effect without a `systemctl restart`. A record becomes a
`Notification` on `home/notify/sentinel`, which `platform-notifier` already delivers; no
topic was added. → ADR 0015 D1 and D3.

**It resumes from a cursor, and a fault at boot is still sent.** The cursor of the last record
handed to the bus goes to `sentinel-cursor.json` under `layout(profile).state`, validated
against `journal.records.CURSOR` on the way in and on the way out. A cursor whose `b=` matches
this boot resumes with `--after-cursor`; one from an earlier boot, or none, reads the boot from
its first record with `--lines=all` — which matters because ADR 0008 cold-boots the Pi nightly,
so "a fault before the sentinel started" is a daily case, not an edge one. `--follow` alone
would start at the boot's last 10 records. The cursor advances only after the
publish succeeded, so a broker that is away holds records back rather than dropping them.
**A level change takes effect from now.** The restarted child starts with `--lines=0`, and
keeps doing so until a record at the new level moves the cursor on, so lowering `critical` to
`warning` sends nothing written before the save. A change that keeps the level resumes after
the cursor. → ADR 0015 D3.
**A cursor or a boot report that cannot be written does not stop the watch.** The sentinel
keeps the cursor in memory and resumes a restarted `journalctl` from it. It holds the reported
boot in memory too, and logs one `error` per run of failed writes. A card the kernel remounted
read-only then costs at most a duplicate alert at the next boot, not every alert after the
first. → ADR 0015 D2; #742.

**Repeats collapse and a storm is capped, because an alert nobody can read is not an alert.**
The key is the unit — or `kernel` — plus the message with its digits replaced, so
`Killed process 1234` and `Killed process 5678` are one fault. The first goes out at once,
repeats within 15 minutes are counted into one follow-up, and across all keys at most 10
messages leave per 10 minutes, after which one message says how many were held back and points
at `/logs`. Those four numbers are constants in `home_platform.sentinel.watch`, not settings.
#579 counted 24 alerts in 15 boots, at most two in any ten minutes, so the cap never came near.
Below `CRITICAL` the sentinel drops records from itself and from `platform-notifier.service`,
which is what stops "the alert could not be delivered" from becoming an alert that cannot be
delivered. → ADR 0015 D4 and D5.

**A unit that restarts on its own is an alert of its own rule, not a lower floor.** systemd
writes both `Watchdog timeout` and `Start request repeated too quickly` at `err`, below the
`CRITICAL` floor, so the sentinel reads `NRestarts` on its tick of the long-running units the
registry marks `restarts`, core's and each enabled add-on's,
instead, through `home_platform.systemd` — the same `systemctl show` reader the dashboard uses.
A manual start resets the count, so any rise is a restart nobody asked for. It opens an episode
for that unit and sends one `Notification`, and further restarts inside the episode are
absorbed. The episode closes once 15 minutes pass with no new restart. The count is taken from
zero rather than from the sentinel's first reading, so its own restart is reported by the
instance that comes back. Its switch is `restarts` on `/settings/notifications`, and the
10-per-10-minutes cap covers it with the journal alerts. → #449.

**A timer that stops firing is an alert of its own rule too.** `active (waiting)` is not
evidence that a timer ran, so the same tick reads `LastTriggerUSecMonotonic` and
`UnitFileState` of every timer in `home_platform.sentinel.timers.LIMITS`. systemd prints the trigger
as a timespan from boot — `13h 58min 34.283975s` — and as `0` when the timer has not fired
this boot, so the idle time is counted from the last trigger or from boot, on the monotonic
clock. A night halted and a day powered off then reset it, and `Persistent=true` catching up
at boot lands well inside the limit. The limits are 15 minutes for the two five-minute timers, 26
hours for the daily one — a day, its 5-minute randomised delay, and an hour for a clock
change — and 5 hours for the four-hourly snapshot. A timer that is inactive is reported as stopped while its unit file is enabled and as
disabled otherwise, never as overdue, and a trigger the reader cannot parse is reported as
unread rather than taken for healthy. A fault has to be seen on two consecutive ticks, so a
timer stopped for a moment by a shutdown or an install is not one, and it then sends one
`Notification` until the timer is healthy again or the fault changes kind. Its switch is
`timers` on `/settings/notifications`, under the same cap. → #451.

**A power loss and a crash or reset are one alert each, under a rule each, and the power
loss starts off.** The sentinel reads the boot ledger (ADR 0022) on its tick until the ledger
holds a row for the running boot — it is ordered `After=journal-archive.service`, whose `boot`
step writes that row, and a row written late is still picked up. The reason of the boot before
it decides: `CRASH_OR_RESET` sends one `warning` under `boot_unexpected`, `POWER_LOSS` one under
`boot_power_loss`, and every other reason, `UNEXPLAINED` included, sends nothing. The power
loss is off by default, because the operator at the wall is its usual cause; a rules file
written before the switch existed lists only what it allows, so it reads with the switch off.
**The alert waits for a synchronised clock**, so it can say how long the Pi was off: the
running boot's start is the time now minus `/proc/uptime`, and after a cut the time off reads
*"at most"*, since the end it starts from is a lower bound. After 15 minutes of uptime without
a synchronised clock it sends anyway and says the time off is not known. The boot it has
decided is written to `sentinel-boot.json` beside the cursor, so a restart and the nightly boot
do not resend; the ledger itself it only reads. An unreadable ledger is logged and sends
nothing. This is not a journal record, so the collapse and the cap do not apply. → ADR 0022,
D2 and D7; #725.

**Every alert is one `warning` line, whether it was sent or not.** Each of the four sentinel
markers — `the journal reported a fault`, `the previous boot did not end in a shutdown`,
`a unit restarted on its own` and `a timer is not firing` — carries `title` and `sent`.
`sent` is `true` only once the bus took the publish, and `false` when the rule is off, the
cap held the alert back or the publish failed. The line is written after the publish,
whether or not it succeeded. `platform-notifier` then logs one `info` line,
`the alert was delivered` per channel, with `channel`, `service` (the sender) and `title`,
never the rendered text or the bot URL. A failure is `the alert could not be delivered` at
`error`. A channel that fails is `degraded` in the notifier's status, named in its detail,
re-probed every 60 s and reported once through the channels still up, down and back
(ADR 0035, D3). So
`journalctl -u platform-notifier` counts what reached the phone, and the sentinel's
`sent=false` lines count what a rule kept back. → #741.

**A card filling within two weeks is one alert, under its own rule, and it is not the
sentinel's.** `platform-metrics` fits a least-squares line to storage free over the last 7
days of `metrics.db`, once an hour, and forecasts nothing before 3 distinct days are there.
When the line crosses `EXHAUSTED` within 14 days it sends one `warning`, and the time of
the newest sample is the clock, so an unsynchronised boot cannot misjudge it. The last
send's time is kept in `metrics.db`, so neither a restart nor the nightly boot resends
inside 24 hours. The three numbers are placeholders until a month of samples has been
read. The storage gauge on `/monitor` carries the forecast whether it alerts or not. Its
switch is `storage_forecast` on `/settings/notifications`. → ADR 0021, D6; #462.

Hardening directives are in [SECURITY.md](SECURITY.md).

## Future integration points

**Server monitoring.** Every long-running service on the platform announces itself with
`SystemStatus` on `home/system/{service}/status`, retained, with a Last Will that flips
it to `offline` when the broker loses the connection; `MqttBus` republishes the last
status a service announced over that Will on every reconnect. `platform-notifier` does this
today; anything added later gets it from `home_platform.presence`. A source
subscribing to `ALL_SERVICE_STATUS` and mapping it to `Signal(kind="alert")` is the
remaining work — `type = "service_status"` — those then flow through the same triage and
briefing stages as email.

There is no log payload on the bus and there is not meant to be one: ADR 0001 D9 chose
journald for logs, so `home/system/{service}/status` is the only topic under that
prefix. Every topic this platform has is in `src/home_platform/bus/contracts.py`; if it
is not there, it does not exist.

**Sensor readings.** Five reading topics exist — temperature, humidity, power, energy and
a door contact, one topic per quantity under `home/{room}/{device}/` — and core's
`platform-readings.service` reads all five, with no add-on enabled. It raises an alert on
`home/notify/readings` only on a **threshold crossing**: `home_platform.readings.watch`
keeps the last band per sensor and quantity, a crossing is a `warning` and a return to
range is `info`, a quantity with no threshold in `[readings]` produces nothing, and a door
contact needs none because its two states are the event. A crossing is under the
`sensor_threshold` rule and a contact change under `sensor_contact`, which starts off so a
door does not page the operator. Configuration names quantities and bounds, never a topic —
the topics are in `contracts.py` and nowhere else. → ADR 0014, D7; ADR 0040, D10.

If you want alerts to become GitHub issues, that is an `IssueSink` port with a `gh`
adapter — additive, and it does not touch the pipeline.

The service registry, log correlation, and starting and stopping units are platform
work rather than agent work, decided in ADR 0010 under #7 and built. That decision did
not settle whether the briefing consumes MQTT directly or reads from the platform's own
store; `platform-readings` settles it for a reading — it subscribes to the bus directly
and keeps its own state — and the service-status source above inherits that answer.

**Knowledge.** `KnowledgeStore.search()` is called from the drafting stage from
P0 onward; the null adapter returns an empty list. Swapping in `sqlite-vec` (runs
in-process on a Pi, no server) plus an embedding provider behind the existing
`LLMProvider` port makes drafts context-aware without a pipeline change.
