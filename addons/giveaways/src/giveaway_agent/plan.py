from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Final, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from home_platform.validation import complaints

KEY: Final = r"^[a-z0-9][a-z0-9-]{0,79}$"
MESSAGE_ID: Final = r"^[A-Za-z0-9_=+/-]{1,512}$"


class PlanError(ValueError):
    pass


class Category(StrEnum):
    MARKETING = "marketing"
    CONFIRM_ENTRY = "confirm_entry"
    ENTERED = "entered"
    WON = "won"
    LOST = "lost"
    SCAM = "scam"
    OTHER = "other"


TRACKED: Final = frozenset({Category.CONFIRM_ENTRY, Category.ENTERED, Category.WON, Category.LOST})


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class GiveawayRef(Model):
    key: str = Field(pattern=KEY)
    sponsor: str = Field(min_length=1, max_length=120)
    prize: str = Field(min_length=1, max_length=200)
    ends_on: date | None = None
    deadline: date | None = None


class Decision(Model):
    id: str = Field(pattern=MESSAGE_ID)
    subject: str = Field(max_length=300)
    sender: str = Field(max_length=320)
    category: Category
    summary: str = Field(min_length=1, max_length=300)
    giveaway: GiveawayRef | None = None

    @model_validator(mode="after")
    def tracked_names_a_giveaway(self) -> Self:
        if self.category in TRACKED and self.giveaway is None:
            raise ValueError(f"a {self.category.value} decision names no giveaway")
        if self.category not in TRACKED and self.giveaway is not None:
            raise ValueError(f"a {self.category.value} decision names a giveaway")
        return self


class Plan(Model):
    decisions: tuple[Decision, ...] = Field(max_length=1000)

    @model_validator(mode="after")
    def each_message_once(self) -> Self:
        ids = [decision.id for decision in self.decisions]
        if len(ids) != len(set(ids)):
            raise ValueError("a message is decided more than once")
        return self


def plan(path: Path) -> Plan:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise PlanError(f"{path} does not exist") from None
    try:
        return Plan.model_validate_json(text)
    except ValidationError as error:
        raise PlanError(f"{path} is not a plan: {complaints(error)}") from None
