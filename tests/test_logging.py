import io
import json
from collections.abc import Iterator

import pytest
import structlog

from home_platform.bus.settings import broker_settings
from home_platform.bus.topics import BusError
from home_platform.logging import CAUSES, configure_logging, describe, get_logger
from home_platform.profile import Profile
from home_platform.registry import MQTT


@pytest.fixture(autouse=True)
def restore_structlog() -> Iterator[None]:
    yield
    structlog.reset_defaults()


def emitted(profile: Profile, level: str, name: str = "warning") -> str:
    stream = io.StringIO()
    configure_logging(profile, level, stream)
    getattr(get_logger("unit"), name)("poll failed")
    return stream.getvalue().strip()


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
    for key in (credential.env_key for credential in MQTT):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("PLATFORM_MQTT_PASSWORD", "hunter2")
    with pytest.raises(BusError) as refused:
        broker_settings("ui", Profile.DEVELOPMENT, "platform-ui.service")

    described = describe(refused.value)

    assert "ValidationError" in described
    assert "mqtt-username" in described
    assert "hunter2" not in described
    assert "input_value" not in described


def test_a_production_warning_reaches_the_journal_as_a_warning() -> None:
    assert emitted(Profile.PRODUCTION, "INFO").startswith("<4>")


@pytest.mark.parametrize(
    ("level", "method", "priority"),
    [
        pytest.param("INFO", "error", "<3>", id="an error outranks a warning"),
        pytest.param("INFO", "info", "<6>", id="an info stays an info"),
        pytest.param("DEBUG", "debug", "<7>", id="a debug is the least severe"),
    ],
)
def test_a_production_line_carries_its_journal_priority(
    level: str, method: str, priority: str
) -> None:
    assert emitted(Profile.PRODUCTION, level, method).startswith(priority)


def test_the_prefix_leaves_the_message_itself_parseable() -> None:
    line = emitted(Profile.PRODUCTION, "INFO")

    record: object = json.loads(line[len("<4>") :])

    assert isinstance(record, dict)
    assert record["event"] == "poll failed"
    assert record["level"] == "warning"


def test_a_development_line_is_not_prefixed_for_a_journal_it_never_reaches() -> None:
    assert not emitted(Profile.DEVELOPMENT, "DEBUG").startswith("<")
