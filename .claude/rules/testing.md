---
paths:
  - "tests/**"
---

# Writing tests here

The invariant — **no test touches production data** — is in the root
instruction file, because a new test file can be written before any existing one
is read. This file is how tests are written once that is settled.

- **Fake adapters implement the same ports.** A test drives the pipeline through
  a fake, never through a provider adapter. Recorded fixtures supply provider
  payloads.
- **Each test gets fresh state** — a temporary SQLite file, not the live one.
  `tmp_path` rather than the profile's state directory.
- **No test authenticates against the real Gmail, Outlook or Telegram account,
  and no test calls a paid LLM provider.** A test that needs a provider response
  uses a recorded fixture.
- **Prompt-injection regression tests are mandatory once drafting lands (P4):**
  a corpus of hostile mails asserting that no recipient escapes the thread and
  no send happens without a confirm tap.

## Conventions this repository already follows

- `asyncio_mode = "auto"`, so an `async def test_…` needs no marker.
- `S101`, `S105` and `S106` are off under `tests/` — `assert` and literal
  tokens in fixtures are the point. Anything else a test needs suppressed gets
  its own `per-file-ignores` entry in `pyproject.toml` rather than a blanket
  widening of `tests/*`.
- Type annotations are required in tests too: `ANN` is on for the whole tree.
- A test that shells out names its binary and gets `S603`/`S607` suppressed for
  that file alone.

## Environment differences

Use `platform.system()`, never `sys.platform`. `mypy` narrows `sys.platform`
according to the machine it runs on, so a `sys.platform` branch is checked
differently on a laptop and on the Linux runner.
