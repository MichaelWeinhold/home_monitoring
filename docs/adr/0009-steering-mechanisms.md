# 9. The rules no mechanism can decide stay prose, and are labelled as prose

- **Status:** Proposed
- **Date:** 2026-12-16
- **Issue:** #193
- **Supersedes:** nothing.

## Context

#193 asked whether anything in the steering set could become a deterministic script or a
skill. Every rule that could became a mechanism, and the kit now decides each of them:
kit ADR 0001, 0004, 0005, 0011 and 0016. What is left here is the part that stays prose.

## Decision

### D7 — What stays prose, and is labelled as prose

- **The architecture rules.** "Import ports, never adapters" is a judgement, and a hook
  approximating it would block correct work.
- **A new config key in `config.example.toml` or `.env.example` in the same commit.**
  Deciding whether a staged diff adds a settings field means reading pydantic models, and
  a guess either nags or misses. **Reopened by** a settings layer where the key set is
  enumerable from one module.
- **A commit-message check in CI.** The history predates the convention. The commit guard
  already refuses a malformed message locally, so the gap is commits made outside an agent
  session, and nothing in the record shows one.

## Consequences

**Nothing refuses a change that breaks these rules.** They hold while an agent reads them
and a review catches what it missed.

## Alternatives considered

**Move everything into hooks.** Rejected because most of these rules are not mechanically
checkable — "the pipeline imports ports, never adapters" is a judgement, and a hook that
approximates it would block correct work. Hooks get the rules that are exactly decidable;
the rest stay instructions, honestly labelled as such.
