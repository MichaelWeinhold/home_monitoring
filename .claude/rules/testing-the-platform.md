---
paths:
  - "tests/**"
  - "addons/*/tests/**"
---

# Testing the platform

The kit's `testing.md` holds the shared test rules; this file holds what this repository
adds to them.

- **Fake adapters implement the same ports.** Drive the pipeline through a fake, never
  through a provider adapter. Recorded fixtures supply provider payloads.
- **Each test gets fresh state** — `tmp_path` and a temporary SQLite file, never the
  profile's state directory.
- **Keep every test off the real Gmail, Outlook and Telegram accounts and off paid LLM
  providers.** A test that needs a provider response uses a recorded
  fixture.
- **Land the prompt-injection corpus with the first `MailWriter` adapter or drafting
  stage**, whichever is first: hostile mails asserting that no recipient escapes the
  thread and no send happens without a confirm tap. → `docs/ROADMAP.md`, *P4 — Drafts*.
- `asyncio_mode = "auto"`, so an `async def test_…` needs no marker.

Debug one test with `-n 0 -p no:randomly`; never raise `timeout`. → ADR 0025.
