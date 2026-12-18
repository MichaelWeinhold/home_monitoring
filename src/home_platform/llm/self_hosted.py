import json
from collections.abc import Mapping, Sequence
from decimal import Decimal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from home_platform.llm.port import (
    LLMMessage,
    LLMResult,
    ProviderError,
    SchemaViolationError,
    Terms,
    Tokens,
)
from home_platform.llm.settings import LLMConfig, LLMEndpoint, family
from home_platform.validation import complaints


class Envelope(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")


class Usage(Envelope):
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)


class Message(Envelope):
    content: str | None = None


class Choice(Envelope):
    message: Message
    finish_reason: str | None = None


class Reply(Envelope):
    model: str
    choices: list[Choice] = Field(min_length=1)
    usage: Usage


def reason(error: httpx.HTTPError) -> str:
    if isinstance(error, httpx.TimeoutException):
        return "timed out"
    if isinstance(error, httpx.ConnectError):
        return "unreachable"
    return type(error).__name__


class SelfHostedProvider:
    def __init__(self, endpoint: str, model: str, client: httpx.AsyncClient) -> None:
        self._endpoint = endpoint
        self._model = model
        self._client = client

    @property
    def name(self) -> str:
        return self._endpoint

    @property
    def terms(self) -> Terms:
        return "self_hosted"

    async def complete(
        self,
        messages: Sequence[LLMMessage],
        schema: Mapping[str, object],
    ) -> LLMResult:
        label = f"{self._endpoint} {self._model}"
        body = {
            "model": self._model,
            "messages": [message.model_dump() for message in messages],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": dict(schema)},
            },
        }
        try:
            response = await self._client.post("chat/completions", json=body)
        except httpx.HTTPError as error:
            raise ProviderError(f"{label} {reason(error)}") from None
        if response.is_error:
            raise ProviderError(f"{label} status {response.status_code}")
        try:
            reply = Reply.model_validate_json(response.content)
        except ValidationError as error:
            raise ProviderError(f"{label} answered out of shape: {complaints(error)}") from None
        tokens = Tokens(
            model=reply.model,
            input_tokens=reply.usage.prompt_tokens,
            output_tokens=reply.usage.completion_tokens,
        )
        choice = reply.choices[0]
        if choice.finish_reason != "stop":
            raise ProviderError(f"{label} stopped on {choice.finish_reason}", tokens)
        text = choice.message.content
        try:
            content: object = json.loads(text) if text is not None else None
        except json.JSONDecodeError:
            content = None
        if not isinstance(content, dict):
            raise SchemaViolationError(f"{label} answered without a JSON object", tokens)
        return LLMResult(
            provider=self._endpoint,
            model=tokens.model,
            content=content,
            input_tokens=tokens.input_tokens,
            output_tokens=tokens.output_tokens,
        )

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> Decimal:
        return Decimal(0)


def client_for(
    endpoint: LLMEndpoint, transport: httpx.AsyncBaseTransport | None
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=f"{str(endpoint.base_url).rstrip('/')}/",
        timeout=endpoint.timeout_seconds,
        transport=transport,
    )


def self_hosted_providers(
    config: LLMConfig,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, SelfHostedProvider]:
    entries = sorted(
        {
            entry
            for route in config.route
            for entry in route.providers
            if family(entry) in config.endpoint
        }
    )
    clients = {
        name: client_for(config.endpoint[name], transport) for name in {family(e) for e in entries}
    }
    return {
        entry: SelfHostedProvider(family(entry), entry.partition(":")[2], clients[family(entry)])
        for entry in entries
    }
