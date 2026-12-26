# LLM providers

Only the ones enabled in `config.toml` `[briefing.llm]`.

- [ ] An API key from the Anthropic Console or Google AI Studio, once a unit loads one;
      `briefing-agent` loads none (#964).
- [ ] A self-hosted model: none until one is measured on the Pi (ADR 0020, D6). Then
      a `[briefing.llm.endpoint.<name>]` with its `base_url` in `config.toml` — no credential.

Open-Meteo needs no key or account.
