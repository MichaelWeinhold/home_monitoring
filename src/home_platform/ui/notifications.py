from dataclasses import dataclass
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from home_platform.notify.rules import Rules, loaded, write
from home_platform.ui.forms import FormError, one, parsed
from home_platform.validation import complaints

LEVEL: Final = "level"
RULE: Final = "rule"
FIELDS: Final = frozenset({LEVEL, RULE})


class NotificationError(FormError):
    pass


@dataclass(frozen=True, slots=True)
class Notifications:
    state: Path

    def current(self) -> Rules:
        return loaded(self.state)

    def store(self, rules: Rules) -> None:
        write(self.state, rules)


def submitted(content_type: str, body: bytes) -> Rules:
    fields = parsed(content_type, body, FIELDS)
    given = {"level": one(fields, LEVEL), "allowed": tuple(fields.get(RULE, []))}
    try:
        return Rules.model_validate(given)
    except ValidationError as error:
        raise NotificationError(complaints(error)) from error
