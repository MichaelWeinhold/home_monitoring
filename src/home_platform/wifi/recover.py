import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from enum import StrEnum
from typing import Final, Protocol

from home_platform.capabilities import Capability, CapabilityError
from home_platform.commands import ask
from home_platform.logging import get_logger
from home_platform.profile import Profile

WIFI: Final = "wifi"
WIRELESS: Final = "802-11-wireless"
IDLE: Final = "disconnected"
CONNECTED: Final = "connected"
AUTOCONNECTS: Final = "yes"
GRACE: Final = timedelta(seconds=30)
TERSE: Final = ("nmcli", "--terse", "--escape", "yes", "--fields")
DEVICES: Final = (*TERSE, "DEVICE,TYPE,STATE", "device", "status")
PROFILES: Final = (
    *TERSE,
    "UUID,TYPE,AUTOCONNECT,AUTOCONNECT-PRIORITY,NAME",
    "connection",
    "show",
)
UP: Final = ("nmcli", "--wait", "25", "connection", "up", "uuid")

log: Final = get_logger("home_platform.wifi")


class Outcome(StrEnum):
    CONNECTED = "the wifi is connected"
    BUSY = "networkmanager is changing the wifi by itself"
    ABSENT = "there is no wifi device"
    UNCONFIGURED = "no wifi connection autoconnects"
    RECOVERED = "the wifi connection was activated again"
    FAILED = "no wifi connection came up"
    UNAVAILABLE = "networkmanager could not be asked"


@dataclass(frozen=True, slots=True)
class Device:
    name: str
    kind: str
    state: str


@dataclass(frozen=True, slots=True)
class Connection:
    uuid: str
    name: str
    priority: int


class NetworkManager(Protocol):
    def devices(self) -> list[Device]: ...

    def connections(self) -> list[Connection]: ...

    def activate(self, connection: Connection) -> None: ...


def fields(line: str) -> list[str]:
    found: list[str] = []
    current: list[str] = []
    escaped = False
    for char in line:
        if escaped:
            current.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == ":":
            found.append("".join(current))
            current = []
        else:
            current.append(char)
    found.append("".join(current))
    return found


def rows(output: str, width: int) -> list[list[str]]:
    parsed = [fields(line) for line in output.splitlines() if line]
    for row in parsed:
        if len(row) != width:
            raise CapabilityError(f"nmcli printed {len(row)} fields where {width} fields belong")
    return parsed


def priority(text: str) -> int:
    try:
        return int(text)
    except ValueError as error:
        raise CapabilityError(f"nmcli printed {text!r} as an autoconnect priority") from error


class Nmcli:
    def __init__(self, profile: Profile) -> None:
        self._profile = profile

    def devices(self) -> list[Device]:
        return [Device(name, kind, state) for name, kind, state in rows(self._ask(DEVICES), 3)]

    def connections(self) -> list[Connection]:
        found = [
            Connection(uuid, name, priority(rank))
            for uuid, kind, autoconnect, rank, name in rows(self._ask(PROFILES), 5)
            if kind == WIRELESS and autoconnect == AUTOCONNECTS
        ]
        return sorted(found, key=lambda connection: -connection.priority)

    def activate(self, connection: Connection) -> None:
        self._ask((*UP, connection.uuid))

    def _ask(self, command: tuple[str, ...]) -> str:
        return ask(self._profile, command, Capability.NETWORK)


@dataclass(frozen=True, slots=True)
class Recoverer:
    manager: NetworkManager
    grace: timedelta = GRACE
    pause: Callable[[float], None] = field(default=time.sleep)

    def tick(self) -> Outcome:
        try:
            return self._decide()
        except CapabilityError as error:
            log.warning("the wifi was not checked", error=str(error))
            return Outcome.UNAVAILABLE

    def _decide(self) -> Outcome:
        standing = self._standing()
        if standing is not None:
            return standing
        self.pause(self.grace.total_seconds())
        standing = self._standing()
        if standing is not None:
            return standing
        return self._recover()

    def _standing(self) -> Outcome | None:
        wifi = [device for device in self.manager.devices() if device.kind == WIFI]
        if not wifi:
            log.error("the wifi cannot be recovered", outcome=Outcome.ABSENT.value)
            return Outcome.ABSENT
        if any(device.state.startswith(CONNECTED) for device in wifi):
            return Outcome.CONNECTED
        if all(device.state != IDLE for device in wifi):
            return Outcome.BUSY
        return None

    def _recover(self) -> Outcome:
        connections = self.manager.connections()
        if not connections:
            log.error("the wifi cannot be recovered", outcome=Outcome.UNCONFIGURED.value)
            return Outcome.UNCONFIGURED
        for connection in connections:
            try:
                self.manager.activate(connection)
            except CapabilityError as error:
                log.warning(
                    "the wifi connection did not come up",
                    connection=connection.name,
                    error=str(error),
                )
                continue
            log.warning(Outcome.RECOVERED.value, connection=connection.name)
            return Outcome.RECOVERED
        log.warning("the wifi stays down until the next tick", outcome=Outcome.FAILED.value)
        return Outcome.FAILED
