import json
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Final

from anthropic import APIError, APIStatusError, APITimeoutError, AsyncAnthropic
from anthropic.types import MessageParam

from home_platform.llm.port import (
    MAX_OUTPUT_TOKENS,
    LLMMessage,
    LLMResult,
    ProviderError,
    SchemaViolationError,
    Terms,
    Tokens,
)
from home_platform.llm.settings import LLMConfig, family

FAMILY: Final = "anthropic"
TIMEOUT_SECONDS: Final = 120.0
MILLION: Final = Decimal(1_000_000)
USD_PER_MTOK: Final[Mapping[str, tuple[Decimal, Decimal]]] = {
    "claude-haiku-4-5": (Decimal("1.00"), Decimal("5.00")),
    "claude-sonnet-5": (Decimal("2.00"), Decimal("10.00")),
}


def reason(error: APIError) -> str:
    if isinstance(error, APITimeoutError):
        return "timed out"
    if isinstance(error, APIStatusError):
        return f"status {error.status_code} ({error.type})"
    return type(error).__name__


class AnthropicProvider:
    def __init__(self, model: str, client: AsyncAnthropic) -> None:
        if model not in USD_PER_MTOK:
            raise ValueError(f"no published rate for {model!r}")
        self._model = model
        self._client = client

    @property
    def name(self) -> str:
        return FAMILY

    @property
    def terms(self) -> Terms:
        return "paid"

    async def complete(
        self,
        messages: Sequence[LLMMessage],
        schema: Mapping[str, object],
    ) -> LLMResult:
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        turns: list[MessageParam] = [
            {"role": "assistant", "content": m.content}
            if m.role == "assistant"
            else {"role": "user", "content": m.content}
            for m in messages
            if m.role != "system"
        ]
        try:
            response = await self._client.messages.create(
                model=self._model,
                max_tokens=MAX_OUTPUT_TOKENS,
                system=system,
                messages=turns,
                output_config={"format": {"type": "json_schema", "schema": dict(schema)}},
            )
        except APIError as error:
            raise ProviderError(f"{FAMILY} {self._model} {reason(error)}") from None
        tokens = Tokens(
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )
        if response.stop_reason != "end_turn":
            raise ProviderError(f"{FAMILY} {self._model} stopped on {response.stop_reason}", tokens)
        text = next((block.text for block in response.content if block.type == "text"), None)
        try:
            content: object = json.loads(text) if text is not None else None
        except json.JSONDecodeError:
            content = None
        if not isinstance(content, dict):
            raise SchemaViolationError(
                f"{FAMILY} {self._model} answered without a JSON object", tokens
            )
        return LLMResult(
            provider=FAMILY,
            model=tokens.model,
            content=content,
            input_tokens=tokens.input_tokens,
            output_tokens=tokens.output_tokens,
        )

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> Decimal:
        per_input, per_output = USD_PER_MTOK[self._model]
        return (input_tokens * per_input + output_tokens * per_output) / MILLION


def anthropic_providers(
    config: LLMConfig,
    api_key: str | None,
    client: AsyncAnthropic | None = None,
) -> dict[str, AnthropicProvider]:
    entries = {
        entry for route in config.route for entry in route.providers if family(entry) == FAMILY
    }
    if not entries or api_key is None:
        return {}
    shared = client or AsyncAnthropic(api_key=api_key, timeout=TIMEOUT_SECONDS, max_retries=0)
    return {entry: AnthropicProvider(entry.partition(":")[2], shared) for entry in sorted(entries)}
