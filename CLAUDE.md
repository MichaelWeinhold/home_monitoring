@AGENTS.md
@docs/agent-kit/CLAUDE.md

# home_monitoring

What is true of this repository alone. The two files above are agent-kit's.

## What this is

A self-hosted home-monitoring system on a Raspberry Pi: a **core** that watches the house
and the host and runs alone, and **add-ons** under `addons/<name>/`, each run only when
`[addons] enabled` names it. → README; ADR 0040.

- **Put home monitoring in core and anything a home-monitoring user could go without in an
  add-on**, in Python, in this repository.
  → `docs/README.md`, *One repository, many services*.
- **Run another repository's service on the Pi only as an add-on pinned to a commit
  here**, under ADR 0031, D3. The Pi is derivable from the tip of `production` plus
  `docs/MANUAL_STEPS.md`.
- **`RasperyPi` and `home-utils` are deprecated — do not read, import, call or re-clone
  them.** → ADR 0004, D2.
- **Define every MQTT topic and its pydantic payload together in
  `src/home_platform/bus/contracts.py`**, and build a topic string nowhere else.
  → `.claude/rules/bus-contracts.md`, ADR 0002.
- **Publish an event on the bus; send a request over the callee's socket.** → ADR 0033.

**Read `docs/ARCHITECTURE.md`, `docs/SECURITY.md`, `docs/ROADMAP.md` and
`docs/MANUAL_STEPS.md` with the files it indexes before changing what they describe.**

## Architecture rules

The numbers are stable: cite them, and keep them consecutive when one is added.

1. **Import ports, never adapters, from the pipeline.** A stage naming a provider errs.
2. **Call a model with no tool but its answer's schema.** Every call returns
   schema-validated JSON; Python acts. A Claude Code session runs with `--tools ""`.
   → ADR 0039, D3.
3. **Compute recipients from the thread.** The drafting schema has no recipient field.
4. **Listen on no network socket beyond the platform UI**, which binds loopback behind a
   tunnel. **Take a request only on a Unix socket** under `/run/home-platform/`.
   Telegram long-polls; an MQTT subscriber opens no port; a notifier channel only sends.
   → `docs/README.md`, *Design commitments*; ADR 0005, D6; 0033; 0035, D7.
5. **Take every environment difference from the profile, never a literal path.** Only
   `home_platform.profile` reads `HOME_PLATFORM_PROFILE` or writes a state or config
   path. Read `/proc`, `/sys`, `/run` or `/var/lib/systemd` only behind a `Capability`;
   no state under `/var/log`; `platform.system()`, never `sys.platform`.
   → `docs/README.md`, *Profiles*.
6. **Add a new `SignalSource` for a new input type**, never a special case in a stage.
7. **Make a new kind of thing additive.** **Import no add-on from core**;
   `tests/test_import_direction.py` fails on one. Import into an add-on only core and the
   library add-ons it declares, never another service add-on; what two share moves into
   core or into a library add-on. → ADR 0040, D1 and D9.
8. **Put anything only the Pi can do behind a `Capability`**, called by `require(...)`.
   **Raise when it is absent**, never return a plausible default. Telegram and MQTT are
   not capabilities. → `docs/README.md`, *Capabilities*.

## Tooling

Python 3.12 and `uv`. `ruff`, `mypy` strict, `pytest`; `structlog` with JSON output.

```bash
uv sync
uv run pytest tests
uv sync --all-packages
uv run ruff check .
uv run ruff format --check .
uv run mypy conftest.py src addons tests scripts .claude/hooks
uv run pytest
uv run python scripts/check_instructions.py
uv run python scripts/agent_kit.py check
uv --directory frontend run npm ci --ignore-scripts
uv --directory frontend run npm run check
uv --directory frontend run npm run build
```

## How work happens here

| Procedure | Read it |
|---|---|
| `.claude/skills/promoting-to-production/SKILL.md` | when a change is ready to go live on the Pi |
| `.claude/skills/using-the-raspberry-pi/SKILL.md` | before the first command on the Pi |
| `.claude/skills/upgrading-the-pi/SKILL.md` | before the first `apt` command of the monthly upgrade |

- **`main` is gated by `scripts/merge_gate.py`**, whose `local / merge-gate` status its
  ruleset requires; the `production` ruleset requires the CI checks `required-checks`
  names, and `production` takes a **merge commit** only. → ADR 0044, D1 and D4;
  `.claude/rules/deployment.md`.
- **The runtime send gate guards the mailbox** — `require_confirm_tap`, recipients from
  the thread, no send without a tap in Telegram. **Weakening it is the one change worth
  stopping to think about.** → `docs/SECURITY.md`, *The send gate*.
- **`uv run python scripts/prompt_audit.py`** runs before a promotion, with no session to
  type into. → `.claude/skills/promoting-to-production/SKILL.md`, step 4.

## Code style

- **Write raw code**: no comments or docstrings. `mypy` strict with `warn_unreachable`;
  **type every value concretely**, never `Any` (`ANN401`).
- **Take external payloads in as `object`** — mail APIs, Telegram, LLM responses — and
  narrow with `isinstance` or a pydantic model at the adapter. Nothing untyped reaches
  the pipeline.

## Validation at the security boundary

**Make every schema we define on a trust boundary an explicit allowlist** — names, types,
enums, size limits, `extra="forbid"`. **Read an envelope we do not own with
`extra="ignore"` stated**, and bound its content where it becomes ours. **Fail hard on an
unexpected field in LLM output.** **Check the Telegram chat ID before parsing an update.**
**Extend a domain type and its boundary schema in the same commit.** → ADR 0034.

**Word a `ValidationError` for a reader with `home_platform.validation.complaints`**,
never by interpolating it. → `.claude/rules/security-boundary.md`.

## Testing and secrets

**Keep every test off production data**: no real Gmail, Outlook or Telegram account,
no paid LLM call. → `.claude/rules/testing-the-platform.md`.

**Keep `config.toml` out of git.** **Add a new config key to `config.example.toml` — an
add-on's to the one in its folder — (behaviour) or `.env.example` (secrets) in the same
commit.** → `docs/SECURITY.md`.
