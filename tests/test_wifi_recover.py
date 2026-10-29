from dataclasses import dataclass, field

import pytest

from home_platform.capabilities import CapabilityError
from home_platform.profile import Profile
from home_platform.wifi.recover import (
    Connection,
    Device,
    Nmcli,
    Outcome,
    Recoverer,
    fields,
)

HOME = Connection("2672d949-40ba-48e8-b7c7-974fc6603d3b", "Burli-Antenne", 0)
SPARE = Connection("5b1f0c3e-0000-4000-8000-000000000001", "Spare", 5)
LISTED = (
    "wlan0:wifi:connected\n"
    "tailscale0:tun:connected (externally)\n"
    "p2p-dev-wlan0:wifi-p2p:disconnected\n"
    "eth0:ethernet:unavailable\n"
)
PROFILES = (
    "2672d949-40ba-48e8-b7c7-974fc6603d3b:802-11-wireless:yes:0:Burli-Antenne\n"
    "8a3f7ebb-5b7d-4bab-be5d-de49210c344e:tun:no:0:tailscale0\n"
    "5b1f0c3e-0000-4000-8000-000000000001:802-11-wireless:yes:5:Spare\n"
    "5b1f0c3e-0000-4000-8000-000000000002:802-11-wireless:no:9:Manual\n"
    "ad3f527f-0aec-311a-b18f-6260acd2e2e0:802-3-ethernet:yes:-999:Wired connection 1\n"
)


def wlan(state: str) -> list[Device]:
    return [Device("wlan0", "wifi", state), Device("p2p-dev-wlan0", "wifi-p2p", "disconnected")]


@dataclass
class FakeManager:
    states: list[str]
    known: list[Connection] = field(default_factory=lambda: [HOME])
    refused: set[str] = field(default_factory=set)
    activated: list[Connection] = field(default_factory=list)
    unreadable: bool = False

    def devices(self) -> list[Device]:
        if self.unreadable:
            raise CapabilityError("nmcli failed")
        state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        return wlan(state)

    def connections(self) -> list[Connection]:
        return self.known

    def activate(self, connection: Connection) -> None:
        self.activated.append(connection)
        if connection.uuid in self.refused:
            raise CapabilityError("nmcli connection up failed")


def recoverer(manager: FakeManager) -> tuple[Recoverer, list[float]]:
    waited: list[float] = []
    return Recoverer(manager, pause=waited.append), waited


def test_a_connection_given_up_on_after_a_failed_rekey_is_activated_again() -> None:
    manager = FakeManager(["disconnected"])
    tick, waited = recoverer(manager)

    assert tick.tick() is Outcome.RECOVERED
    assert manager.activated == [HOME]
    assert waited == [30.0]


def test_a_connected_wifi_is_left_alone_and_nothing_waits() -> None:
    manager = FakeManager(["connected"])
    tick, waited = recoverer(manager)

    assert tick.tick() is Outcome.CONNECTED
    assert manager.activated == []
    assert waited == []


def test_a_reconnect_networkmanager_finishes_inside_the_grace_is_left_alone() -> None:
    manager = FakeManager(["disconnected", "connecting (configuring)"])
    tick, _ = recoverer(manager)

    assert tick.tick() is Outcome.BUSY
    assert manager.activated == []


@pytest.mark.parametrize("state", ["connecting (prepare)", "unavailable", "deactivating"])
def test_a_device_on_its_way_somewhere_is_not_interrupted(state: str) -> None:
    manager = FakeManager([state])
    tick, waited = recoverer(manager)

    assert tick.tick() is Outcome.BUSY
    assert manager.activated == []
    assert waited == []


def test_the_highest_priority_connection_that_comes_up_wins() -> None:
    manager = FakeManager(["disconnected"], known=[SPARE, HOME], refused={SPARE.uuid})
    tick, _ = recoverer(manager)

    assert tick.tick() is Outcome.RECOVERED
    assert manager.activated == [SPARE, HOME]


def test_every_connection_refusing_is_a_failure_the_next_tick_retries() -> None:
    manager = FakeManager(["disconnected"], refused={HOME.uuid})
    tick, _ = recoverer(manager)

    assert tick.tick() is Outcome.FAILED


def test_no_autoconnecting_wifi_connection_is_named_not_guessed() -> None:
    manager = FakeManager(["disconnected"], known=[])
    tick, _ = recoverer(manager)

    assert tick.tick() is Outcome.UNCONFIGURED
    assert manager.activated == []


def test_a_host_without_a_wifi_device_is_reported() -> None:
    class Wired(FakeManager):
        def devices(self) -> list[Device]:
            return [Device("eth0", "ethernet", "connected")]

    tick, _ = recoverer(Wired(["connected"]))

    assert tick.tick() is Outcome.ABSENT


def test_networkmanager_that_cannot_be_asked_is_unavailable() -> None:
    tick, _ = recoverer(FakeManager(["connected"], unreadable=True))

    assert tick.tick() is Outcome.UNAVAILABLE


def test_terse_fields_split_on_unescaped_colons_only() -> None:
    assert fields("a\\:b:c\\\\:d") == ["a:b", "c\\", "d"]
    assert fields("uuid:802-11-wireless:yes:0:") == ["uuid", "802-11-wireless", "yes", "0", ""]


def test_nmcli_reads_devices_and_autoconnecting_wifi_connections_by_priority(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, ...]] = []

    def answer(profile: Profile, command: tuple[str, ...], *_: object) -> str:
        calls.append(command)
        return PROFILES if "connection" in command else LISTED

    monkeypatch.setattr("home_platform.wifi.recover.ask", answer)
    nmcli = Nmcli(Profile.PRODUCTION)

    assert nmcli.devices()[0] == Device("wlan0", "wifi", "connected")
    assert nmcli.connections() == [SPARE, HOME]
    nmcli.activate(HOME)
    assert calls[-1][-3:] == ("up", "uuid", HOME.uuid)


def test_nmcli_output_of_the_wrong_shape_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("home_platform.wifi.recover.ask", lambda *_: "wlan0:wifi\n")

    with pytest.raises(CapabilityError, match="3 fields"):
        Nmcli(Profile.PRODUCTION).devices()


def test_nmcli_is_refused_off_the_pi() -> None:
    with pytest.raises(CapabilityError, match="network"):
        Nmcli(Profile.DEVELOPMENT).devices()
