import pytest

from home_platform.bus.settings import ENV_KEYS, broker_settings
from home_platform.bus.topics import BusError
from home_platform.logging import CAUSES, describe
from home_platform.profile import Profile


def test_an_exception_is_named_beside_its_message() -> None:
    assert describe(RuntimeError("broker went away")) == "RuntimeError: broker went away"


def test_an_argument_less_exception_still_names_its_class() -> None:
    assert describe(RuntimeError()) == "RuntimeError: "


def test_a_chain_is_rendered_outermost_first() -> None:
    cause = TimeoutError("no CONNACK")
    error = OSError("connect failed")
    error.__cause__ = cause
    assert describe(error) == "OSError: connect failed, caused by TimeoutError: no CONNACK"


def test_a_chain_is_bounded_so_a_cycle_cannot_hang_the_logger() -> None:
    first = RuntimeError("first")
    second = RuntimeError("second")
    first.__cause__ = second
    second.__cause__ = first
    assert describe(first).count(", caused by ") == CAUSES - 1


def test_a_validation_error_in_the_chain_never_carries_the_value_it_was_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("MQTT_PASSWORD", "hunter2")
    with pytest.raises(BusError) as refused:
        broker_settings("ui", Profile.DEVELOPMENT)

    described = describe(refused.value)

    assert "ValidationError" in described
    assert "MQTT_USERNAME" in described
    assert "hunter2" not in described
    assert "input_value" not in described
