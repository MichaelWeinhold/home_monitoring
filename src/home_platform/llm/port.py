from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

type Terms = Literal["unpaid", "paid", "self_hosted"]
type Payload = Literal["personal", "nonpersonal"]


class LLMError(RuntimeError):
    pass


class ProviderError(LLMError):
    pass


class DegradedModeError(LLMError):
    pass


class PayloadRefusedError(LLMError):
    pass


class SchemaViolationError(LLMError):
    pass


class LLMMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    role: Literal["system", "user", "assistant"]
    content: str


class LLMResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str
    model: str
    content: Mapping[str, object]
    input_tokens: int
    output_tokens: int


class LLMProvider(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def terms(self) -> Terms: ...

    async def complete(
        self,
        messages: Sequence[LLMMessage],
        schema: Mapping[str, object],
    ) -> LLMResult: ...

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> Decimal: ...


def permits(payload: Payload, terms: Terms) -> bool:
    return payload == "nonpersonal" or terms != "unpaid"
