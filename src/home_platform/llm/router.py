from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Final
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ValidationError

from home_platform.llm.breaker import Breaker
from home_platform.llm.fence import Untrusted, fenced
from home_platform.llm.ledger import Usage, UsageLedger
from home_platform.llm.port import (
    DegradedModeError,
    LLMProvider,
    PayloadRefusedError,
    ProviderError,
    QuotaExhaustedError,
    SchemaViolationError,
    Tokens,
    permits,
)
from home_platform.llm.settings import LLMConfig
from home_platform.logging import get_logger
from home_platform.validation import complaints

log: Final = get_logger("home_platform.llm")


def now_utc() -> datetime:
    return datetime.now(UTC)


def next_midnight(now: datetime, zone: ZoneInfo) -> datetime:
    tomorrow = now.astimezone(zone).date() + timedelta(days=1)
    return datetime.combine(tomorrow, time(), tzinfo=zone)


def leaves_open(node: object) -> bool:
    if isinstance(node, dict):
        if node.get("type") == "object" and node.get("additionalProperties") is not False:
            return True
        return any(leaves_open(value) for value in node.values())
    if isinstance(node, list):
        return any(leaves_open(value) for value in node)
    return False


def closed_schema(schema: type[BaseModel]) -> dict[str, object]:
    document = schema.model_json_schema()
    if leaves_open(document):
        raise TypeError(f"{schema.__name__} leaves an object open to unexpected fields")
    return document


@dataclass(frozen=True, slots=True)
class Completion[T: BaseModel]:
    value: T
    provider: str
    model: str


class LLMRouter:
    def __init__(
        self,
        config: LLMConfig,
        providers: Mapping[str, LLMProvider],
        ledger: UsageLedger,
        zone: ZoneInfo,
        clock: Callable[[], datetime] = now_utc,
    ) -> None:
        self._config = config
        self._providers = providers
        self._ledger = ledger
        self._zone = zone
        self._clock = clock
        self._breakers: defaultdict[str, Breaker] = defaultdict(Breaker)
        self._spent_until: dict[str, datetime] = {}

    async def complete[T: BaseModel](
        self,
        task: str,
        instructions: str,
        material: Sequence[Untrusted],
        schema: type[T],
    ) -> Completion[T]:
        route = self._config.route_for(task)
        if route is None:
            raise DegradedModeError(f"no route serves {task!r}")
        document = closed_schema(schema)
        messages = fenced(instructions, material)
        for entry in route.providers:
            provider = self._providers.get(entry)
            if provider is None:
                log.info("provider not configured", task=task, entry=entry)
                continue
            if not permits(route.payload, provider.terms):
                raise PayloadRefusedError(
                    f"route {task!r} carries {route.payload} payload, "
                    f"and {entry!r} has {provider.terms} terms"
                )
            now = self._clock()
            day = now.astimezone(self._zone).date()
            breaker = self._breakers[entry]
            if not breaker.allows(now):
                log.info("provider breaker open", task=task, entry=entry)
                continue
            until = self._spent_until.get(entry)
            if until is not None and now < until:
                log.info("provider quota spent", task=task, entry=entry, until=until.isoformat())
                continue
            if self._exhausted(day, provider.name):
                log.info("provider budget spent", task=task, entry=entry)
                continue
            try:
                result = await provider.complete(messages, document)
            except QuotaExhaustedError as error:
                self._spent_until[entry] = next_midnight(now, error.resets)
                log.warning("provider quota exhausted", task=task, entry=entry, reason=str(error))
                continue
            except ProviderError as error:
                self._record(day, task, provider, error.tokens)
                breaker.failed(now)
                log.warning("provider failed", task=task, entry=entry, reason=str(error))
                continue
            except SchemaViolationError as error:
                self._record(day, task, provider, error.tokens)
                breaker.failed(now)
                raise
            self._record(
                day,
                task,
                provider,
                Tokens(
                    model=result.model,
                    input_tokens=result.input_tokens,
                    output_tokens=result.output_tokens,
                ),
            )
            try:
                value = schema.model_validate(dict(result.content))
            except ValidationError as error:
                breaker.failed(now)
                raise SchemaViolationError(
                    f"{entry!r} answered {task!r} outside its schema: {complaints(error)}"
                ) from None
            breaker.succeeded()
            return Completion(value=value, provider=result.provider, model=result.model)
        raise DegradedModeError(f"every provider for {task!r} is unavailable")

    def _record(self, day: date, task: str, provider: LLMProvider, tokens: Tokens | None) -> None:
        if tokens is None:
            return
        self._ledger.record(
            day,
            Usage(
                provider=provider.name,
                model=tokens.model,
                task=task,
                input_tokens=tokens.input_tokens,
                output_tokens=tokens.output_tokens,
                cost=provider.estimate_cost(tokens.input_tokens, tokens.output_tokens),
            ),
        )

    def _exhausted(self, day: date, provider: str) -> bool:
        budget = self._config.budget.get(provider)
        if budget is None:
            return False
        spent = self._ledger.spent(day, provider)
        if budget.eur_per_day is not None and spent.eur >= Decimal(str(budget.eur_per_day)):
            return True
        return budget.requests_per_day is not None and spent.requests >= budget.requests_per_day
