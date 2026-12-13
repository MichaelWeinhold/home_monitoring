# 34. Envelopes we do not own ignore unknown fields; schemas we define stay strict

- **Status:** Accepted
- **Date:** 2026-12-13
- **Issue:** #662
- **Amends:** the allowlist directive in `AGENTS.md`, *Validation at the security boundary*,
  and `.claude/rules/security-boundary.md`, both rewritten in place. ADR 0020 D8 points here.

## Context

Walk part 3 (#577) re-examined every rule that governs `llm/`. The directive says: "Make
every schema on a trust boundary an explicit allowlist — field names, types, enums, size
limits — never a shape check." Read literally, that covers a provider's response envelope
too, and a strict envelope would refuse any field the provider adds. The code does the
opposite, rightly, and nothing records why.

### What exists

Read on `origin/main` at `1d1a7a3` on 2026-12-13.

| Source we do not own | How it is read | Unknown fields |
|---|---|---|
| Gemini, self-hosted LLM response (`llm/gemini.py`, `llm/self_hosted.py`) | pydantic `Envelope` models, `frozen` | ignored, **by pydantic's default**, never stated |
| Anthropic response (`llm/anthropic.py`) | the SDK's types | ignored by the SDK; #666 replaces them with an envelope model |
| Graph and OAuth replies (`giveaway_agent/graph.py`, `auth.py`) | pydantic `Reply` models | ignored, stated as `extra="ignore"` |
| Telegram updates (`adapters/telegram/`) | `isinstance` narrowing of 2–4 fields | never read; chat ID checked first |
| `journalctl` JSON (`journal/records.py`) | `isinstance` narrowing | never read; `MESSAGE` truncated to `MESSAGE_LIMIT` |

Every model we define is already `extra="forbid"`: bus payloads (`bus/topics.py`), settings
and config tables, state and ledger files, `Untrusted`, `LLMMessage`, the giveaway plan.
The LLM answer schema is closed by `closed_schema` before a call. So the code is consistent;
the gap is that the directive says otherwise, and two adapters reach the right behaviour by
not saying anything.

No field read from a foreign envelope carries a size limit. Mail and page text become
`Untrusted` before a prompt, which #665 bounds.

## Decision

### D1 — What we define is strict; an envelope we do not own reads what it needs

A schema we define is an explicit allowlist with `extra="forbid"`, and an unknown field is a
hard failure: an LLM answer, a bus payload, a settings file or table, a state file, a socket
request contract (ADR 0033). We are both ends of it, so an unknown field is a bug or an
attack, and failing hard costs nothing legitimate.

An envelope we do not own — a provider's HTTP response, a Graph or OAuth reply, a Telegram
update, a `journalctl` record — reads only the fields it needs and ignores the rest. Its
owner adds fields without notice and calls that compatible; a strict envelope would turn each
addition into an outage of the part that reads it.

### D2 — The ignore is stated, never inherited

A pydantic model for a foreign envelope states `extra="ignore"` on its base. Pydantic's
default happens to be `ignore`, but a model that states nothing cannot be told apart from one
whose author forgot `forbid`. Stating it makes `forbid` and `ignore` the only two values
anyone writes, each a decision. `isinstance` narrowing of a handful of fields (Telegram,
`journalctl`) reads only what it names and needs no model.

### D3 — Inside a foreign envelope, the fields we read stay strict

Every field we read is typed, and a type mismatch fails the parse — a `ProviderError` in an
LLM adapter, which the router counts. A field is given a default only where the API omits it
to mean that value: Gemini's token counts, which proto3 JSON drops when zero, are the case.
A field the API always sends is required, so its absence fails rather than reading as zero.

### D4 — A size limit sits where foreign content becomes ours

The size limits the directive asks for are enforced where content from an envelope enters a
type we define — `Untrusted`, a `Signal`, a domain type — not on the envelope field it came
in on. That is the one place every source passes through on its way to a prompt, a draft or
a log, so one limit covers every adapter. `Untrusted.content`'s limit is #665's; the
`journalctl` truncation already sits at this point.

### D5 — Where the rule lives

The `AGENTS.md` directive and `.claude/rules/security-boundary.md` are rewritten in place to
D1–D4. ADR 0020 D8 keeps the answer schema strict and points here for the envelope around it.

## Follow-ups

Filed under #662.

1. #699 — a `Chore:` to state `extra="ignore"` on the Gemini and self-hosted `Envelope` bases, to
   state `extra` on every pydantic model under `src/`, and to hold that with a test (D2).

The Anthropic adapter over `httpx` (#666) builds its envelope to this ADR.

## Consequences

- The directive now matches the code, and a reader of an envelope model sees which kind of
  boundary it is from its config line.
- A provider adding a field changes nothing; a provider renaming or retyping a field we read
  fails the parse and degrades through the router, never silently reads a default.
- A new adapter has one more line to write, and the test from the follow-up refuses a model
  that leaves `extra` unstated.

## Alternatives considered

**`extra="forbid"` on envelopes too**, the directive read literally. Rejected: each field a
provider adds would stop the part that reads it until someone ships a model change, with no
security gained, since the extra field is never read. **Reopens** if a provider we read
versions its API so that an added field is a breaking, announced change.

**`isinstance` narrowing everywhere instead of models.** No pydantic on foreign input.
Rejected for envelopes with nested lists and aliases (Gemini, Graph): hand narrowing grows
into an untyped parser. Kept where 2–4 fields are read. **Reopens** if pydantic is ever
removed from the project.

**A byte cap on every foreign HTTP response**, read by streaming. Rejected: every source is
TLS-authenticated to its owner, and D4's limit bounds what reaches a prompt or a log. **Reopens**
with a source that is not authenticated, such as a scraped page or a LAN device.

**Size limits on the envelope fields themselves.** Rejected: one limit per field per adapter,
each a guess at the provider's maximum, where D4 puts one limit at the point the content is
used. **Reopens** if a foreign field is stored or logged without becoming one of our types.

## Sources

- #577, Stage 2 (*Re-examine*), the third amendment; Stage 3, finding F2.
- pydantic, *Model config*, `extra`: the default is `ignore`.
- Protocol Buffers, *JSON mapping*: a field holding its default value is omitted.
