from pathlib import Path

import pytest
from structlog.testing import capture_logs

from home_platform.addons import Addon, compose
from home_platform.audit import FILENAME, NOBODY, Audit, Result
from home_platform.bus.contracts import Notification, Severity
from home_platform.bus.topics import BusError
from home_platform.capabilities import CapabilityError
from home_platform.journal.markers import Marker
from home_platform.registry import Control, Outbound, Unit
from home_platform.systemd import Observed
from home_platform.ui.control import Controller, Outcome
from home_platform.ui.units import SELF, command

ME = "michi@example.com"
AGENT = Unit("sample.service", Control.FULL, Outbound.NONE)
REGISTERED = compose(("sample",), {"sample": Addon("sample", (AGENT,))}).units
UI = next(unit for unit in REGISTERED if unit.name == "platform-ui.service")
BROKER = next(unit for unit in REGISTERED if unit.name == "mosquitto.service")


POLKIT = (
    "Failed to stop platform-ui.service: Access denied\n"
    "See system logs and 'systemctl status platform-ui.service' for details.\n"
)


class Units:
    registered: tuple[Unit, ...] = REGISTERED

    def __init__(self, status: int = 0, present: bool = True, reason: str = "") -> None:
        self.status = status
        self.present = present
        self.reason = reason
        self.acted: list[tuple[str, str]] = []

    async def observe(self) -> dict[str, Observed]:
        return {AGENT.name: Observed("loaded", "inactive", "dead", 0, None)}

    async def act(self, unit: str, verb: str) -> tuple[int, str]:
        if not self.present:
            raise CapabilityError("systemd needs the Raspberry Pi")
        self.acted.append((unit, verb))
        return self.status, self.reason


class Announcer:
    def __init__(self, failing: bool = False) -> None:
        self.failing = failing
        self.sent: list[Notification] = []

    async def notify(self, notification: Notification) -> None:
        if self.failing:
            raise BusError("the broker is not reachable")
        self.sent.append(notification)


def controller(tmp_path: Path, units: Units, announcer: Announcer | None = None) -> Controller:
    return Controller(units, Audit(tmp_path / FILENAME), announcer or Announcer())


def test_systemctl_is_never_allowed_to_ask_for_a_password() -> None:
    assert command(AGENT.name, "stop") == [
        "systemctl",
        "--no-ask-password",
        "stop",
        AGENT.name,
    ]


def test_the_ui_restarting_itself_is_queued_so_its_own_request_can_return() -> None:
    assert UI.name == SELF
    assert command(UI.name, "restart") == [
        "systemctl",
        "--no-ask-password",
        "--no-block",
        "restart",
        UI.name,
    ]


async def test_a_stop_is_recorded_run_read_back_and_announced(tmp_path: Path) -> None:
    units, announcer = Units(), Announcer()
    control = controller(tmp_path, units, announcer)

    outcome = await control.perform(ME, AGENT, "stop", same_site=True)

    assert outcome.result is Result.DONE
    assert units.acted == [(AGENT.name, "stop")]
    [record] = control.audit.recent()
    assert (record.login, record.result, record.status, record.state) == (
        ME,
        Result.DONE,
        0,
        "inactive",
    )
    assert announcer.sent[0].severity is Severity.WARNING
    assert announcer.sent[0].title == "stop sample.service: done"
    assert ME in announcer.sent[0].body


async def test_a_failed_verb_is_recorded_with_its_exit_status(tmp_path: Path) -> None:
    control = controller(tmp_path, Units(status=1))

    assert (await control.perform(ME, AGENT, "start", same_site=True)).result is Result.FAILED
    assert control.audit.recent()[0].status == 1


async def test_a_failed_verb_logs_systemctls_whole_reason_and_returns_it(tmp_path: Path) -> None:
    control = controller(tmp_path, Units(status=4, reason=POLKIT.strip()))

    with capture_logs() as entries:
        outcome = await control.perform(ME, AGENT, "restart", same_site=True)

    assert outcome == Outcome(Result.FAILED, POLKIT.strip(), "inactive")
    [entry] = [entry for entry in entries if entry["event"] == Marker.UNIT_CONTROL]
    assert (entry["status"], entry["reason"]) == (4, POLKIT.strip())


@pytest.mark.parametrize(
    ("login", "unit", "verb", "same_site"),
    [
        (None, AGENT, "stop", True),
        (ME, AGENT, "stop", False),
        (ME, UI, "stop", True),
        (ME, BROKER, "stop", True),
    ],
)
async def test_a_request_outside_the_grant_is_refused_before_systemctl_and_audited(
    tmp_path: Path, login: str | None, unit: Unit, verb: str, same_site: bool
) -> None:
    units, announcer = Units(), Announcer()
    control = controller(tmp_path, units, announcer)

    outcome = await control.perform(login, unit, verb, same_site)

    assert outcome.result is Result.REFUSED
    assert units.acted == []
    [record] = control.audit.recent()
    assert record.result is Result.REFUSED
    assert record.login == (login or NOBODY)
    assert announcer.sent[0].title.endswith(": refused")


async def test_off_the_pi_the_request_is_audited_as_failed_and_raises(tmp_path: Path) -> None:
    control = controller(tmp_path, Units(present=False))

    with pytest.raises(CapabilityError):
        await control.perform(ME, AGENT, "stop", same_site=True)
    assert control.audit.recent()[0].result is Result.FAILED


async def test_an_unreachable_bus_does_not_undo_the_record(tmp_path: Path) -> None:
    control = controller(tmp_path, Units(), Announcer(failing=True))

    assert (await control.perform(ME, AGENT, "stop", same_site=True)).result is Result.DONE
    assert control.audit.recent()[0].result is Result.DONE
