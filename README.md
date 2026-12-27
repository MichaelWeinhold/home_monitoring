# home_monitoring

![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![Raspberry Pi](https://img.shields.io/badge/runs_on-Raspberry_Pi-C51A4A?logo=raspberrypi&logoColor=white)
![mypy strict](https://img.shields.io/badge/types-mypy_strict-2A6DB2)
![License MIT](https://img.shields.io/badge/license-MIT-green)

**Self-hosted monitoring for a Raspberry Pi.** Sensor readings, the journal, boots,
updates and the host's health become Telegram alerts and one web UI. Each part is a small
sandboxed systemd unit, and every decision behind it is written down.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/dashboard-dark.png">
  <img alt="The dashboard: six services online, each with its systemd and bus state" src="docs/images/dashboard-light.png">
</picture>

<sub>Screenshots use sample data.</sub>

## What it watches

| | Watches | You get |
|---|---|---|
| 🌡️ **Sensors** | temperature, humidity, power, door contacts over MQTT (no node built yet) | an alert when a reading crosses a threshold, and when it is back |
| 🚨 **Journal** | every record at critical or worse | an alert at once, repeats collapsed |
| 📈 **Host health** | temperature, storage, memory, load, fan, once a minute | charts, and how many days the storage lasts at this rate |
| 🔁 **Boots** | how each run ended, and how long the Pi was off | a boot history |
| 📦 **Updates** | what apt still has to install | an alert when it changes, and weekly while due |
| 😴 **Sleep & Wi-Fi** | a sleep schedule, and a dropped Wi-Fi link | a Pi that halts and wakes on time, and reconnects |
| 🩺 **Itself** | every unit's systemd and bus state, with a Last Will | the dashboard above |

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/monitor-dark.png">
  <img alt="The Monitor page: live gauges with their last 24 hours, a gap where the Pi slept" src="docs/images/monitor-light.png">
</picture>

## How it fits together

```mermaid
flowchart LR
  nodes["sensor nodes"] -->|readings| broker
  subgraph pi["Raspberry Pi"]
    broker[("mosquitto<br/>one account per unit")]
    watchers["platform-readings<br/>platform-sentinel<br/>platform-metrics<br/>platform-updates"]
    addons["add-ons, when enabled"]
    notifier["platform-notifier"]
    ui["platform-ui<br/>on loopback"]
    host["journal-archive<br/>pi-sleep · pi-wifi"]
    state[("journal · boot ledger<br/>metrics · sleep schedule")]
    broker -->|readings| watchers
    watchers -->|alerts, status| broker
    addons -->|status| broker
    broker -->|alerts| notifier
    broker -->|status| ui
    watchers --> state
    host --> state
    state --> ui
  end
  notifier --> telegram["Telegram"]
  browser["browser on the tailnet"] -->|tailscale serve| ui
```

- 🔒 **Nothing listens on the network.** The UI binds loopback and is reached through a
  tunnel; everything else dials out.
- 🧾 **Every bus topic is typed.** A payload on the wrong topic fails `mypy --strict`.
- 🧱 **Every unit is sandboxed**: its own user, `ProtectSystem=strict`, an outbound class.
  → [docs/SECURITY.md](docs/SECURITY.md)
- 📜 **Every decision is an ADR**, with what was rejected and what would reopen it.

## How it is built

Agents write most of the code here, and gates hold every change to the same path:

```mermaid
flowchart LR
  issue["groomed issue"] --> tree["own worktree<br/>and branch"]
  tree --> hooks["hooks: branch, message,<br/>ruff · mypy · pytest"]
  hooks --> pr["pull request"]
  pr --> checks["required checks"]
  checks --> main["main<br/>squash merge"]
  main --> prod["production<br/>merge commit"]
  prod --> pi["install.sh<br/>on the Pi"]
```

The rules agents follow are [AGENTS.md](AGENTS.md) and [CLAUDE.md](CLAUDE.md). The *why*
behind them is the long tour, [docs/README.md](docs/README.md).

## Run it

You need a Raspberry Pi 4 or 5 on 64-bit Raspberry Pi OS, Python 3.12 with
[uv](https://docs.astral.sh/uv/), mosquitto, and a Telegram bot.

```bash
cp .env.example .env && chmod 600 .env
cp config.example.toml config.toml
uv sync
uv run platform-ui check-config
./deploy/systemd/install.sh
```

Every service has a `check-config` that catches a typo before systemd does. Local
development, Docker and the broker accounts are in
[docs/README.md](docs/README.md#running-it); the console steps are
[docs/MANUAL_STEPS.md](docs/MANUAL_STEPS.md).

## Add-ons

Optional packages under `addons/`, each on only while `[addons] enabled` names it.
Turning one off leaves nothing behind.

| Add-on | What it does | Today |
|---|---|---|
| `briefing` | a daily Telegram briefing: mail, calendar, weather, drafted replies | answers `/ping`; the morning message is [#780](https://github.com/MichaelWeinhold/home_monitoring/issues/780) |
| `giveaways` | triages giveaway mail | a library the briefing runs, and a command |
| `llm` | routes each model call to Anthropic, Gemini or a self-hosted model | a library |

The agent never sends mail itself: a reply is a draft until you tap send in Telegram, and
only to the thread's own participants.

## Docs

| | |
|---|---|
| [docs/README.md](docs/README.md) | the design in full: the bus, profiles, capabilities, add-ons |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | the parts, storage and deployment |
| [docs/SECURITY.md](docs/SECURITY.md) | the threat model |
| [docs/ROADMAP.md](docs/ROADMAP.md) | what comes next |
| [docs/adr/](docs/adr/) | every decision |

## License

MIT, in [LICENSE](LICENSE). The repository takes no outside contributions. To report a
vulnerability, follow [.github/SECURITY.md](.github/SECURITY.md).
