import asyncio
from dataclasses import dataclass, field
from typing import Self

import aiomqtt
import pytest
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.reasoncodes import ReasonCode

from home_platform.bus.contracts import ALL_SERVICE_STATUS, service_status
from home_platform.bus.mqtt import (
    Attempt,
    Delivery,
    Reach,
    Verdict,
    attempt_connection,
    attempt_read,
    probe_identifier,
    verdict,
)
from home_platform.bus.settings import BrokerSettings

REFUSALS = [
    4,
    5,
    ReasonCode(PacketTypes.CONNACK, "Bad user name or password"),
    ReasonCode(PacketTypes.CONNACK, "Not authorized"),
]
UNAVAILABLE = ReasonCode(PacketTypes.CONNACK, "Server unavailable")


@dataclass
class StubClient:
    error: BaseException | None = None
    delay: float = 0.0

    async def __aenter__(self) -> Self:
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error is not None:
            raise self.error
        return self

    async def __aexit__(self, *_: object) -> None:
        return None


@dataclass
class Calls:
    captured: list[dict[str, object]] = field(default_factory=list)
    error: BaseException | None = None
    delay: float = 0.0

    def __call__(self, **keywords: object) -> StubClient:
        self.captured.append(keywords)
        return StubClient(self.error, self.delay)


@pytest.fixture
def settings() -> BrokerSettings:
    return BrokerSettings(
        identifier="check-broker",
        username="platform",
        password="hunter2",
        connect_timeout_seconds=0.05,
    )


def install(monkeypatch: pytest.MonkeyPatch, calls: Calls) -> Calls:
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", calls)
    return calls


async def test_a_broker_that_accepts_the_connection_reports_accepted(
    settings: BrokerSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    install(monkeypatch, Calls())
    assert await attempt_connection(settings) == Attempt(Reach.ACCEPTED)


@pytest.mark.parametrize("code", REFUSALS)
async def test_an_authentication_refusal_reports_refused(
    settings: BrokerSettings, monkeypatch: pytest.MonkeyPatch, code: int | ReasonCode
) -> None:
    install(monkeypatch, Calls(error=aiomqtt.MqttCodeError(code, "refused")))
    assert (await attempt_connection(settings)).reach is Reach.REFUSED


async def test_a_refusal_that_is_not_about_credentials_is_not_reported_as_one(
    settings: BrokerSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    install(monkeypatch, Calls(error=aiomqtt.MqttCodeError(UNAVAILABLE, "unavailable")))
    attempt = await attempt_connection(settings)
    assert attempt.reach is Reach.UNREACHABLE
    assert "MqttCodeError" in attempt.detail


async def test_a_broker_that_is_not_there_reports_unreachable(
    settings: BrokerSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    install(monkeypatch, Calls(error=aiomqtt.MqttError("[Errno 61] Connection refused")))
    attempt = await attempt_connection(settings)
    assert attempt.reach is Reach.UNREACHABLE
    assert "Errno 61" in attempt.detail


async def test_a_broker_that_never_answers_reports_unreachable_with_the_timeout(
    settings: BrokerSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    install(monkeypatch, Calls(delay=5.0))
    attempt = await attempt_connection(settings)
    assert attempt.reach is Reach.UNREACHABLE
    assert "0.05 seconds" in attempt.detail


async def test_the_anonymous_probe_offers_no_credential_under_its_own_identifier(
    settings: BrokerSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = install(monkeypatch, Calls())
    await attempt_connection(settings, anonymous=True)
    await attempt_connection(settings)
    anonymous, credential = calls.captured
    assert anonymous["username"] is None
    assert anonymous["password"] is None
    assert anonymous["identifier"] == "check-broker-anonymous"
    assert credential["username"] == "platform"
    assert credential["identifier"] == "check-broker"


async def test_the_probe_carries_no_last_will_so_it_publishes_nothing(
    settings: BrokerSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = install(monkeypatch, Calls())
    await attempt_connection(settings)
    assert "will" not in calls.captured[0]


def test_an_identifier_stays_inside_the_twenty_three_characters_a_broker_may_allow() -> None:
    assert len(probe_identifier("check-broker", anonymous=True)) <= 23


def test_an_accepted_anonymous_connection_means_nothing_is_enforced() -> None:
    assert verdict(Attempt(Reach.ACCEPTED), Attempt(Reach.ACCEPTED)) is Verdict.NOT_ENFORCED
    assert verdict(Attempt(Reach.REFUSED), Attempt(Reach.ACCEPTED)) is Verdict.NOT_ENFORCED


def test_a_refused_anonymous_connection_and_an_accepted_account_is_enforcement() -> None:
    assert verdict(Attempt(Reach.ACCEPTED), Attempt(Reach.REFUSED)) is Verdict.ENFORCED


def test_both_refused_means_the_services_are_locked_out() -> None:
    assert verdict(Attempt(Reach.REFUSED), Attempt(Reach.REFUSED)) is Verdict.LOCKED_OUT


@pytest.mark.parametrize(
    ("credential", "anonymous"),
    [
        (Reach.UNREACHABLE, Reach.UNREACHABLE),
        (Reach.ACCEPTED, Reach.UNREACHABLE),
        (Reach.UNREACHABLE, Reach.ACCEPTED),
    ],
)
def test_an_unreachable_probe_proves_nothing(credential: Reach, anonymous: Reach) -> None:
    assert verdict(Attempt(credential), Attempt(anonymous)) is Verdict.UNREACHABLE


@dataclass
class RetainingClient:
    topics: tuple[str, ...]
    subscribed: list[str] = field(default_factory=list)

    def __call__(self, **_: object) -> Self:
        return self

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def subscribe(self, subscription_filter: str, **_: object) -> None:
        self.subscribed.append(subscription_filter)

    @property
    def messages(self) -> Self:
        return self

    def __aiter__(self) -> Self:
        return self

    async def __anext__(self) -> aiomqtt.Message:
        if not self.topics:
            await asyncio.sleep(3600)
        topic, *rest = self.topics
        self.topics = tuple(rest)
        return aiomqtt.Message(topic, b"{}", qos=1, retain=True, mid=1, properties=None)


@pytest.fixture
def quick_window(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("home_platform.bus.mqtt.RETAINED_WINDOW_SECONDS", 0.05)


async def test_a_read_reports_every_retained_topic_the_broker_delivers(
    settings: BrokerSettings, monkeypatch: pytest.MonkeyPatch, quick_window: None
) -> None:
    statuses = tuple(service_status(name).path for name in ("sentinel", "metrics"))
    client = RetainingClient(statuses)
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", client)

    delivery = await attempt_read(settings, ALL_SERVICE_STATUS.filter)

    assert delivery == Delivery(Reach.ACCEPTED, statuses)
    assert client.subscribed == [ALL_SERVICE_STATUS.filter]


async def test_a_read_the_broker_withholds_reports_nothing_delivered(
    settings: BrokerSettings, monkeypatch: pytest.MonkeyPatch, quick_window: None
) -> None:
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", RetainingClient(()))

    assert await attempt_read(settings, ALL_SERVICE_STATUS.filter) == Delivery(Reach.ACCEPTED)


async def test_a_read_offers_the_account_under_its_own_identifier(
    settings: BrokerSettings, monkeypatch: pytest.MonkeyPatch, quick_window: None
) -> None:
    calls = install(monkeypatch, Calls(error=aiomqtt.MqttError("[Errno 61] Connection refused")))

    delivery = await attempt_read(settings, ALL_SERVICE_STATUS.filter)

    assert delivery.reach is Reach.UNREACHABLE
    assert "Errno 61" in delivery.detail
    [offered] = calls.captured
    assert offered["username"] == "platform"
    assert offered["identifier"] == "check-broker-read"
    assert "will" not in offered


@pytest.mark.parametrize("code", REFUSALS)
async def test_a_read_refused_at_connect_reports_refused(
    settings: BrokerSettings, monkeypatch: pytest.MonkeyPatch, code: int | ReasonCode
) -> None:
    install(monkeypatch, Calls(error=aiomqtt.MqttCodeError(code, "refused")))

    assert (await attempt_read(settings, ALL_SERVICE_STATUS.filter)).reach is Reach.REFUSED


async def test_a_read_from_a_broker_that_never_answers_reports_the_timeout(
    settings: BrokerSettings, monkeypatch: pytest.MonkeyPatch, quick_window: None
) -> None:
    install(monkeypatch, Calls(delay=5.0))

    delivery = await attempt_read(settings, ALL_SERVICE_STATUS.filter)

    assert delivery.reach is Reach.UNREACHABLE
    assert "0.05 seconds" in delivery.detail
