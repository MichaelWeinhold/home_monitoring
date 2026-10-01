---
paths:
  - "src/briefing_agent/**"
  - "src/home_platform/**"
---

# The trust boundaries

The invariant is in the root instruction file and is deliberately **not**
path-scoped: a security rule must not depend on a glob matching. This file is
the detail behind it.

Schemas on a trust boundary mirror the domain types as an explicit **allowlist**
— field names, types, enums and size limits — not just a shape check.

## LLM output

- Every response is validated against a strict schema with
  `additionalProperties: false`. **An unexpected field is a hard failure**, not a
  field that gets ignored.
- Architecture rules 2 and 3 — the LLM never gets a tool, recipients are
  computed from the thread — are enforced *here*, in the schema. The drafting
  schema has no recipient field, and adding one is not a refactor.
- External payloads — mail APIs, Telegram, LLM responses — enter as `object` and
  are narrowed with `isinstance`, or are parsed into pydantic models at the
  adapter boundary. Nothing untyped reaches the pipeline.

## Telegram input

- **Chat ID is checked before an update is parsed**, not after.
- Callback payloads are validated against the draft or task they claim to
  reference — a callback naming a draft it does not own is a hard failure.
- Telegram is long-polling, which is how architecture rule 4 holds: nothing
  here opens a port.

## The send gate

`require_confirm_tap`, recipients computed from the thread, no send without a
tap in Telegram. There is no human review gate on this repository, so the
runtime send gate carries the weight alone — a merge gate delays code, it never
stopped a send. **Weakening it is the one change worth stopping to think about.**

## Settings and bus payloads

Under `src/home_platform/**`, which is why this file loads there too. The agent's
pipeline is not the only trust boundary: `.env` and the bus are the other two.

- **A `ValidationError` is never interpolated into a message.**
  `home_platform.validation.complaints` formats `loc` and `msg` from
  `error.errors(include_input=False)`, and every site that reports a rejected
  model goes through it. Unformatted, a missing field and a `model_validator`
  each attach the model's **whole input** to the error, which is how
  `platform-notifier check-config` printed `PLATFORM_BOT_TOKEN` whenever
  `PLATFORM_CHAT_ID` was absent — the state a first run is in.
- **A test for this has to use a leaking shape.** A field-level failure prints
  only the offending value, so a test built on a bad port passes whether or not
  the leak is fixed. Pin it to a missing field or to a model validator. → #116.
- **`Model` is `extra="forbid"` and `frozen=True`**, so an unknown key in an MQTT
  payload or a settings dict is a hard failure rather than a silent drop — the
  allowlist rule above, applied to the bus.

## When a domain type grows

Extending a domain type means extending its boundary schema **in the same
commit**. A domain field that the boundary schema does not know about is either
unreachable or a hole, and which one it is should not depend on reading two
commits.

Read `docs/SECURITY.md` for the threat model these rules come from.
