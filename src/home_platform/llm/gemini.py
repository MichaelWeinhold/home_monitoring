import json
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Final
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic.alias_generators import to_camel

from home_platform.llm.port import (
    MAX_OUTPUT_TOKENS,
    LLMMessage,
    LLMResult,
    ProviderError,
    QuotaExhaustedError,
    SchemaViolationError,
    Terms,
    Tokens,
)
from home_platform.llm.settings import LLMConfig, family
from home_platform.validation import complaints

FAMILY: Final = "gemini"
BASE_URL: Final = "https://generativelanguage.googleapis.com/v1beta/"
TIMEOUT_SECONDS: Final = 120.0
MILLION: Final = Decimal(1_000_000)
QUOTA_FAILURE: Final = "type.googleapis.com/google.rpc.QuotaFailure"
PER_DAY: Final = "PerDay"
QUOTA_RESETS: Final = ZoneInfo("America/Los_Angeles")
USD_PER_MTOK: Final[Mapping[str, tuple[Decimal, Decimal]]] = {
    "gemini-flash-latest": (Decimal("1.50"), Decimal("7.50")),
    "gemini-pro-latest": (Decimal("2.00"), Decimal("12.00")),
}


class Envelope(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", alias_generator=to_camel)


class Part(Envelope):
    text: str | None = None
    thought: bool = False


class Content(Envelope):
    parts: list[Part] = Field(default_factory=list)


class Candidate(Envelope):
    content: Content | None = None
    finish_reason: str | None = None


class Feedback(Envelope):
    block_reason: str | None = None


class Usage(Envelope):
    prompt_token_count: int = Field(default=0, ge=0)
    candidates_token_count: int = Field(default=0, ge=0)
    thoughts_token_count: int = Field(default=0, ge=0)


class Reply(Envelope):
    candidates: list[Candidate] = Field(default_factory=list)
    prompt_feedback: Feedback | None = None
    usage_metadata: Usage
    model_version: str


class Violation(Envelope):
    quota_id: str = ""


class Detail(Envelope):
    type: str = Field(alias="@type")
    violations: list[Violation] = Field(default_factory=list)


class Failure(Envelope):
    status: str = ""
    details: list[Detail] = Field(default_factory=list)


class Refusal(Envelope):
    error: Failure


def daily_quota_spent(response: httpx.Response) -> bool:
    try:
        refusal = Refusal.model_validate_json(response.content)
    except ValidationError:
        return False
    return any(
        detail.type == QUOTA_FAILURE and any(PER_DAY in v.quota_id for v in detail.violations)
        for detail in refusal.error.details
    )


def reason(error: httpx.HTTPError) -> str:
    if isinstance(error, httpx.TimeoutException):
        return "timed out"
    if isinstance(error, httpx.ConnectError):
        return "unreachable"
    return type(error).__name__


class GeminiProvider:
    def __init__(self, model: str, terms: Terms, client: httpx.AsyncClient) -> None:
        if terms == "self_hosted":
            raise ValueError(f"{FAMILY} is never self-hosted")
        if terms == "paid" and model not in USD_PER_MTOK:
            raise ValueError(f"no published rate for {model!r}")
        self._model = model
        self._terms: Terms = terms
        self._client = client

    @property
    def name(self) -> str:
        return FAMILY

    @property
    def terms(self) -> Terms:
        return self._terms

    async def complete(
        self,
        messages: Sequence[LLMMessage],
        schema: Mapping[str, object],
    ) -> LLMResult:
        label = f"{FAMILY} {self._model}"
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [
                {
                    "role": "model" if m.role == "assistant" else "user",
                    "parts": [{"text": m.content}],
                }
                for m in messages
                if m.role != "system"
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": dict(schema),
                "maxOutputTokens": MAX_OUTPUT_TOKENS,
            },
        }
        try:
            response = await self._client.post(f"models/{self._model}:generateContent", json=body)
        except httpx.HTTPError as error:
            raise ProviderError(f"{label} {reason(error)}") from None
        if response.status_code == httpx.codes.TOO_MANY_REQUESTS and daily_quota_spent(response):
            raise QuotaExhaustedError(f"{label} spent its daily quota", QUOTA_RESETS)
        if response.is_error:
            raise ProviderError(f"{label} status {response.status_code}")
        try:
            reply = Reply.model_validate_json(response.content)
        except ValidationError as error:
            raise ProviderError(f"{label} answered out of shape: {complaints(error)}") from None
        usage = reply.usage_metadata
        tokens = Tokens(
            model=reply.model_version,
            input_tokens=usage.prompt_token_count,
            output_tokens=usage.candidates_token_count + usage.thoughts_token_count,
        )
        if not reply.candidates:
            blocked = reply.prompt_feedback.block_reason if reply.prompt_feedback else None
            raise ProviderError(f"{label} answered no candidate ({blocked})", tokens)
        candidate = reply.candidates[0]
        if candidate.finish_reason != "STOP":
            raise ProviderError(f"{label} stopped on {candidate.finish_reason}", tokens)
        parts = candidate.content.parts if candidate.content else []
        text = "".join(part.text for part in parts if part.text is not None and not part.thought)
        try:
            content: object = json.loads(text)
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
        if self._terms == "unpaid":
            return Decimal(0)
        per_input, per_output = USD_PER_MTOK[self._model]
        return (input_tokens * per_input + output_tokens * per_output) / MILLION


def gemini_providers(
    config: LLMConfig,
    api_key: str | None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, GeminiProvider]:
    entries = {
        entry for route in config.route for entry in route.providers if family(entry) == FAMILY
    }
    if not entries or api_key is None:
        return {}
    terms = config.terms[FAMILY]
    client = httpx.AsyncClient(
        base_url=BASE_URL,
        headers={"x-goog-api-key": api_key},
        timeout=TIMEOUT_SECONDS,
        transport=transport,
    )
    return {
        entry: GeminiProvider(entry.partition(":")[2], terms, client) for entry in sorted(entries)
    }
