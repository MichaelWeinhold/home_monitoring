import json
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Annotated, Final, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Discriminator, Field, Tag, ValidationError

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
from home_platform.validation import complaints

FAMILY: Final = "anthropic"
BASE_URL: Final = "https://api.anthropic.com/v1/"
API_VERSION: Final = "2026-10-21"
TIMEOUT_SECONDS: Final = 120.0
MILLION: Final = Decimal(1_000_000)
USD_PER_MTOK: Final[Mapping[str, tuple[Decimal, Decimal]]] = {
    "claude-haiku-4-5": (Decimal("1.00"), Decimal("5.00")),
    "claude-sonnet-5": (Decimal("2.00"), Decimal("10.00")),
}


class Envelope(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class Text(Envelope):
    type: Literal["text"]
    text: str


class Other(Envelope):
    type: str


def kind(block: object) -> str:
    return "text" if isinstance(block, dict) and block.get("type") == "text" else "other"


type Block = Annotated[
    Annotated[Text, Tag("text")] | Annotated[Other, Tag("other")], Discriminator(kind)
]


class Usage(Envelope):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)


class Reply(Envelope):
    model: str
    content: list[Block]
    stop_reason: str | None
    usage: Usage


class Problem(Envelope):
    type: str


class Failure(Envelope):
    error: Problem


def status(response: httpx.Response) -> str:
    try:
        failure = Failure.model_validate_json(response.content)
    except ValidationError:
        return f"status {response.status_code}"
    return f"status {response.status_code} ({failure.error.type})"


def reason(error: httpx.HTTPError) -> str:
    if isinstance(error, httpx.TimeoutException):
        return "timed out"
    if isinstance(error, httpx.ConnectError):
        return "unreachable"
    return type(error).__name__


class AnthropicProvider:
    def __init__(self, model: str, client: httpx.AsyncClient) -> None:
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
        label = f"{FAMILY} {self._model}"
        body = {
            "model": self._model,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "system": "\n\n".join(m.content for m in messages if m.role == "system"),
            "messages": [
                {"role": m.role, "content": m.content} for m in messages if m.role != "system"
            ],
            "output_config": {"format": {"type": "json_schema", "schema": dict(schema)}},
        }
        try:
            response = await self._client.post("messages", json=body)
        except httpx.HTTPError as error:
            raise ProviderError(f"{label} {reason(error)}") from None
        if response.is_error:
            raise ProviderError(f"{label} {status(response)}")
        try:
            reply = Reply.model_validate_json(response.content)
        except ValidationError as error:
            raise ProviderError(f"{label} answered out of shape: {complaints(error)}") from None
        tokens = Tokens(
            model=reply.model,
            input_tokens=reply.usage.input_tokens,
            output_tokens=reply.usage.output_tokens,
        )
        if reply.stop_reason != "end_turn":
            raise ProviderError(f"{label} stopped on {reply.stop_reason}", tokens)
        text = next((block.text for block in reply.content if isinstance(block, Text)), None)
        try:
            content: object = json.loads(text) if text is not None else None
        except json.JSONDecodeError:
            content = None
        if not isinstance(content, dict):
            raise SchemaViolationError(f"{label} answered without a JSON object", tokens)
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
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, AnthropicProvider]:
    entries = {
        entry for route in config.route for entry in route.providers if family(entry) == FAMILY
    }
    if not entries or api_key is None:
        return {}
    client = httpx.AsyncClient(
        base_url=BASE_URL,
        headers={"x-api-key": api_key, "anthropic-version": API_VERSION},
        timeout=TIMEOUT_SECONDS,
        transport=transport,
    )
    return {entry: AnthropicProvider(entry.partition(":")[2], client) for entry in sorted(entries)}
