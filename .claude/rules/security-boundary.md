---
paths:
  - "src/briefing_agent/**"
  - "src/home_platform/**"
---

# The trust boundaries

Schemas on a trust boundary mirror the domain types as an explicit **allowlist** — field
names, types, enums and size limits — never a shape check.

## LLM output

- Validate every response against a strict schema with `additionalProperties: false`.
  **An unexpected field is a hard failure**, never ignored.
- Architecture rules 2 and 3 are enforced *here*, in the schema. **The drafting schema
  has no recipient field; adding one is not a refactor.**

## Telegram input

- **Check the chat ID before an update is parsed**, not after.
- Validate a callback payload against the draft or task it claims to reference — a
  callback naming a draft it does not own is a hard failure.

## The send gate

`require_confirm_tap`, recipients computed from the thread, no send without a tap in
Telegram. There is no human review gate, so the runtime send gate carries the weight
alone. **Weakening it is the one change worth stopping to think about.**

## Settings and bus payloads

Settings files, credentials and the bus are trust boundaries too.

- **Never interpolate a `ValidationError` into a message.** Report every rejected model
  through `home_platform.validation.complaints`, which formats `loc` and `msg` from
  `error.errors(include_input=False)`.
- **Test it with a leaking shape** — a missing field or a model validator. A field-level
  failure prints only the offending value, so it passes whether or not the leak is
  fixed. → #116.
- **`Model` is `extra="forbid"` and `frozen=True`**: an unknown key in an MQTT payload or
  a settings dict is a hard failure.

## When a domain type grows

Extend its boundary schema **in the same commit**.

→ `docs/SECURITY.md` for the threat model.
