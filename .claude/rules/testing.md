---
paths:
  - "tests/**"
---

# Writing tests here

- **Fake adapters implement the same ports.** Drive the pipeline through a fake, never
  through a provider adapter. Recorded fixtures supply provider payloads.
- **Each test gets fresh state** — `tmp_path` and a temporary SQLite file, never the
  profile's state directory.
- **No test authenticates against the real Gmail, Outlook or Telegram account, and no
  test calls a paid LLM provider.** A test that needs a provider response uses a recorded
  fixture.
- **Land the prompt-injection corpus with the first `MailWriter` adapter or drafting
  stage**, whichever is first: hostile mails asserting that no recipient escapes the
  thread and no send happens without a confirm tap. → `docs/ROADMAP.md`, *P4 — Drafts*.

## Conventions this repository already follows

- `asyncio_mode = "auto"`, so an `async def test_…` needs no marker.
- `S101`, `S105` and `S106` are off under `tests/`. Give anything else a test needs
  suppressed its own `per-file-ignores` entry in `pyproject.toml`, never a blanket
  widening of `tests/*`.
- Annotate tests too: `ANN` is on for the whole tree.
- A test that shells out names its binary and gets `S603`/`S607` suppressed for that
  file alone.

## Running the suite

Replay a red with the `--randomly-seed=<n>` it printed, never a retry. → ADR 0025.
Debug one test with `-n 0 -p no:randomly`; never pin an order or raise `timeout`.
