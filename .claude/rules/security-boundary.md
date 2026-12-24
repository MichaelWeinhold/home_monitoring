---
paths:
  - "src/briefing_agent/**"
  - "src/home_platform/**"
  - "addons/*/src/**"
---

# The trust boundaries

A schema we define — an LLM answer, a bus payload, settings, a state file, a request
contract — is an explicit **allowlist**: field names, types, enums, size limits and
`extra="forbid"`, so an unknown key is a hard failure. Never a shape check.

**Test a `complaints()` path with a leaking shape** — a missing field or a model
validator. A field-level failure prints only the offending value, so it passes whether or
not the leak is fixed. → #116.

## Envelopes we do not own

- Read a foreign response — provider, Graph, OAuth, Telegram, `journalctl` — with
  **`extra="ignore"` stated on its model**, or by `isinstance` narrowing; never by
  pydantic's default.
- Type every field read; default one only where the API omits it to mean that value.
- Bound its content where it becomes ours (`Untrusted`, a `Signal`), not on the
  envelope. → ADR 0034.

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

→ `docs/SECURITY.md` for the threat model.
