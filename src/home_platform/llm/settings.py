from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from home_platform.llm.port import Payload, Terms, permits


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


def family(entry: str) -> str:
    return entry.partition(":")[0]


class LLMRoute(Section):
    task: str
    payload: Payload = "personal"
    providers: list[str] = Field(min_length=1)


class LLMBudget(Section):
    eur_per_day: float | None = Field(default=None, ge=0.0)
    requests_per_day: int | None = Field(default=None, ge=0)


class LLMConfig(Section):
    default_task: str = "triage"
    route: list[LLMRoute] = Field(default_factory=list)
    budget: dict[str, LLMBudget] = Field(default_factory=dict)
    terms: dict[str, Terms] = Field(default_factory=dict)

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
