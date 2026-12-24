# LLM providers

Only the ones enabled in `config.toml` `[briefing.llm]`.

- [ ] Anthropic Console → API key → `ANTHROPIC_API_KEY`.
- [ ] Google AI Studio → API key → `GEMINI_API_KEY`.
- [ ] A self-hosted model: none until one is measured on the Pi (ADR 0020, D6). Then
      a `[briefing.llm.endpoint.<name>]` with its `base_url` in `config.toml` — no credential.

Open-Meteo needs no key or account.
