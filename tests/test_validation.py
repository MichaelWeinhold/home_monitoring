from __future__ import annotations

from typing import Self

import pytest
from pydantic import BaseModel, Field, ValidationError, model_validator

from home_platform.validation import complaints

SECRET = "AAHfakebottokenvalue"


class Settings(BaseModel):
    token: str = Field(min_length=1)
    chat_id: int
    port: int = Field(default=1883, ge=1, le=65535)
    username: str | None = None
    password: str | None = None

    @model_validator(mode="after")
    def credential_is_whole(self) -> Self:
        if (self.username is None) != (self.password is None):
            raise ValueError("a broker account is both or neither")
        return self


def refusal(**values: object) -> str:
    with pytest.raises(ValidationError) as error:
        Settings.model_validate(values)
    return complaints(error.value)


def test_a_missing_field_does_not_carry_the_values_that_were_given() -> None:
    message = refusal(token=SECRET)

    assert "chat_id" in message
    assert SECRET not in message
    assert "input_value" not in message


def test_a_model_validator_does_not_carry_the_values_that_were_given() -> None:
    message = refusal(token=SECRET, chat_id=1, password=SECRET)

    assert "both or neither" in message
    assert SECRET not in message
    assert "input_value" not in message


def test_a_field_failure_names_the_field_and_the_reason() -> None:
    message = refusal(token=SECRET, chat_id=1, port=99999)

    assert message.startswith("port: ")
    assert "65535" in message
    assert SECRET not in message


def test_the_prefix_pydantic_puts_on_a_value_error_is_stripped() -> None:
    assert "Value error" not in refusal(token=SECRET, chat_id=1, password=SECRET)


def test_every_failure_is_reported_not_only_the_first() -> None:
    message = refusal(port=99999)

    assert "token" in message
    assert "chat_id" in message
    assert "port" in message
    assert message.count("; ") == 2
