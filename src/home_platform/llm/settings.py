import ipaddress
import re
from typing import Final, Self

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, field_validator, model_validator

from home_platform.llm.port import Payload, Terms, permits

HOSTED: Final = frozenset({"anthropic", "gemini"})
DECLARED: Final = frozenset({"gemini"})
ENDPOINT_NAME: Final = re.compile(r"[a-z0-9][a-z0-9_-]*")
TAILNET: Final = ipaddress.ip_network("100.64.0.0/10")


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


def family(entry: str) -> str:
    return entry.partition(":")[0]


def private(url: AnyHttpUrl) -> bool:
    if url.scheme == "https":
        return True
    host = (url.host or "").strip("[]").lower()
    if host == "localhost" or host.endswith(".ts.net"):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address in TAILNET


class LLMRoute(Section):
    task: str
    payload: Payload = "personal"
    providers: list[str] = Field(min_length=1)


class LLMBudget(Section):
    eur_per_day: float | None = Field(default=None, ge=0.0)
    requests_per_day: int | None = Field(default=None, ge=0)


class LLMEndpoint(Section):
    base_url: AnyHttpUrl
    timeout_seconds: float = Field(default=120.0, gt=0.0)

    @field_validator("base_url")
    @classmethod
    def cleartext_stays_private(cls, url: AnyHttpUrl) -> AnyHttpUrl:
        if not private(url):
            raise ValueError("a plain-http base_url is neither loopback nor on the tailnet")
        return url


class LLMConfig(Section):
    default_task: str = "triage"
    route: list[LLMRoute] = Field(default_factory=list)
    budget: dict[str, LLMBudget] = Field(default_factory=dict)
    terms: dict[str, Terms] = Field(default_factory=dict)
    endpoint: dict[str, LLMEndpoint] = Field(default_factory=dict)

    @model_validator(mode="after")
    def endpoints_are_plain_unhosted_names(self) -> Self:
        for name in self.endpoint:
            if not ENDPOINT_NAME.fullmatch(name):
                raise ValueError(f"endpoint {name!r} is not a lowercase name")
            if name in HOSTED:
                raise ValueError(f"endpoint {name!r} is a hosted provider family")
        return self

    @model_validator(mode="after")
    def declared_families_carry_terms(self) -> Self:
        for route in self.route:
            for entry in route.providers:
                if family(entry) in DECLARED and family(entry) not in self.terms:
                    raise ValueError(
                        f"route {route.task!r} names {entry!r}, "
                        f"and [llm.terms] declares no terms for {family(entry)!r}"
                    )
        return self

    @model_validator(mode="after")
    def personal_routes_avoid_unpaid_terms(self) -> Self:
        for route in self.route:
            for entry in route.providers:
                terms = self.terms.get(family(entry))
                if terms is not None and not permits(route.payload, terms):
                    raise ValueError(
                        f"route {route.task!r} carries {route.payload} payload, "
                        f"and {entry!r} has {terms} terms"
                    )
        return self

    def route_for(self, task: str) -> LLMRoute | None:
        return next((route for route in self.route if route.task == task), None)

    def providers_for(self, task: str) -> list[str]:
        route = self.route_for(task)
        return [] if route is None else list(route.providers)
