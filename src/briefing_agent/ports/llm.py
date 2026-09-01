from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict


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

    async def complete(
        self,
        messages: Sequence[LLMMessage],
        schema: Mapping[str, object],
    ) -> LLMResult: ...

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> Decimal: ...
