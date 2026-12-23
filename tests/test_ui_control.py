from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from structlog.testing import capture_logs

from home_platform.audit import FILENAME, NOBODY, Audit, Result
from home_platform.bus.contracts import Notification, Severity
from home_platform.bus.topics import BusError
from home_platform.capabilities import CapabilityError
from home_platform.journal.markers import Marker
from home_platform.journal.records import Entry, JournalError
from home_platform.notify.rules import FILENAME as RULES
from home_platform.profile import Profile
from home_platform.registry import UNITS, Unit
from home_platform.systemd import Observed
from home_platform.ui.app import build_app
from home_platform.ui.boots import Boots
from home_platform.ui.control import ControlError, Controller, Outcome, requested
from home_platform.ui.identity import HEADER
from home_platform.ui.journal import Filter
from home_platform.ui.monitor import Monitor
from home_platform.ui.notifications import Notifications
from home_platform.ui.parts import Parts
from home_platform.ui.power import Power
from home_platform.ui.status import StatusBoard
from home_platform.ui.units import SELF, command

ME = "michi@example.com"
FORM = "application/x-www-form-urlencoded"
EXAMPLE_CONFIG = Path(__file__).resolve().parents[1] / "config.example.toml"
AGENT = next(unit for unit in UNITS if unit.name == "briefing-agent.service")
UI = next(unit for unit in UNITS if unit.name == "platform-ui.service")
BROKER = next(unit for unit in UNITS if unit.name == "mosquitto.service")


class NoJournal:
    async def newest(self, chosen: Filter) -> list[Entry]:
        return []

    async def older(self, before: str, chosen: Filter) -> list[Entry]:
        return []

    def follow(self, after: str | None, chosen: Filter) -> AsyncGenerator[list[Entry], None]:
        raise JournalError("no journal in this test")

    def archived(self) -> int:
        return 0


POLKIT = (
    "Failed to stop platform-ui.service: Access denied\n"
    "See system logs and 'systemctl status platform-ui.service' for details.\n"
)


class Units:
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


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (b"unit=briefing-agent.service&verb=stop", (AGENT, "stop")),
        (b"verb=restart&unit=platform-ui.service", (UI, "restart")),
        (b"unit=mosquitto.service&verb=stop", (BROKER, "stop")),
    ],
)
def test_a_form_names_a_registered_unit_and_one_of_three_verbs(
    body: bytes, expected: tuple[Unit, str]
) -> None:
    assert requested(FORM, body) == expected


@pytest.mark.parametrize(
    ("content_type", "body"),
    [
        ("text/plain", b"unit=briefing-agent.service&verb=stop"),
        (FORM, b"unit=ssh.service&verb=stop"),
        (FORM, b"unit=briefing-agent.service&verb=kill"),
        (FORM, b"unit=briefing-agent.service&verb=stop&verb=start"),
        (FORM, b"unit=briefing-agent.service&verb=stop&extra=1"),
        (FORM, b"unit=briefing-agent.service"),
        (FORM, b"\xff"),
        (FORM, b"unit=briefing-agent.service&verb=stop&" + b"x" * 5000),
    ],
)
def test_anything_else_is_not_a_control_form(content_type: str, body: bytes) -> None:
    with pytest.raises(ControlError):
        requested(content_type, body)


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
    assert announcer.sent[0].title == "stop briefing-agent.service: done"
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


def page(tmp_path: Path, units: Units) -> TestClient:
    power = Power(tmp_path / "sleep-schedule.json", EXAMPLE_CONFIG)
    app = build_app(
        Parts(
            StatusBoard(),
            NoJournal(),
            power,
            units,
            controller(tmp_path, units),
            Monitor(Profile.DEVELOPMENT),
            Notifications(tmp_path / RULES),
            Boots(Profile.DEVELOPMENT),
        )
    )
    return TestClient(app, follow_redirects=False)


def test_a_stop_from_the_page_redirects_back_to_the_dashboard(tmp_path: Path) -> None:
    units = Units()

    response = page(tmp_path, units).post(
        "/units",
        content=b"unit=briefing-agent.service&verb=stop",
        headers={HEADER: ME, "content-type": FORM, "sec-fetch-site": "same-origin"},
    )

    assert response.status_code == 303
    assert units.acted == [(AGENT.name, "stop")]


def test_a_failed_stop_shows_the_first_line_of_systemctls_reason(tmp_path: Path) -> None:
    units = Units(status=4, reason=POLKIT.strip())

    response = page(tmp_path, units).post(
        "/units",
        content=b"unit=briefing-agent.service&verb=stop",
        headers={HEADER: ME, "content-type": FORM, "sec-fetch-site": "same-origin"},
    )

    assert response.status_code == 502
    assert (
        "stop briefing-agent.service failed: Failed to stop platform-ui.service: Access denied"
        in (response.text)
    )
    assert "See system logs" not in response.text


def test_a_failed_stop_without_a_reason_says_so(tmp_path: Path) -> None:
    response = page(tmp_path, Units(status=1)).post(
        "/units",
        content=b"unit=briefing-agent.service&verb=stop",
        headers={HEADER: ME, "content-type": FORM, "sec-fetch-site": "same-origin"},
    )

    assert response.status_code == 502
    assert "systemctl gave no reason" in response.text


@pytest.mark.parametrize(
    "headers",
    [
        {"content-type": FORM},
        {HEADER: ME, "content-type": FORM, "sec-fetch-site": "cross-site"},
        {HEADER: ME, "content-type": FORM, "sec-fetch-site": "same-site"},
    ],
)
def test_a_request_without_a_login_or_from_another_site_is_refused(
    tmp_path: Path, headers: dict[str, str]
) -> None:
    units = Units()

    response = page(tmp_path, units).post(
        "/units", content=b"unit=briefing-agent.service&verb=stop", headers=headers
    )

    assert response.status_code == 403
    assert units.acted == []


def test_a_malformed_form_is_rejected_and_never_audited(tmp_path: Path) -> None:
    client = page(tmp_path, Units())

    response = client.post(
        "/units", content=b"unit=ssh.service&verb=stop", headers={HEADER: ME, "content-type": FORM}
    )

    assert response.status_code == 400
    assert "ssh.service" not in client.get("/").text


def test_the_dashboard_offers_each_unit_only_its_own_verbs_and_only_to_a_viewer(
    tmp_path: Path,
) -> None:
    client = page(tmp_path, Units())

    anonymous = client.get("/").text
    viewer = client.get("/", headers={HEADER: ME}).text

    assert 'action="/units"' not in anonymous
    assert viewer.count('name="verb"') == len(AGENT.verbs)
    assert 'value="stop"' in viewer


def test_the_dashboard_shows_no_audit_rows(tmp_path: Path) -> None:
    client = page(tmp_path, Units())
    Audit(tmp_path / FILENAME).request(ME, AGENT.name, "restart")

    text = client.get("/", headers={HEADER: ME}).text

    assert "Recent actions" not in text
    assert "never returned" not in text


def test_the_dashboard_shows_each_units_declared_credentials(tmp_path: Path) -> None:
    text = page(tmp_path, Units()).get("/", headers={HEADER: ME}).text

    for unit in UNITS:
        for credential in unit.credentials:
            assert f"<code>{credential.store}</code>" in text
    assert text.count('class="credentials"') == sum(1 for unit in UNITS if unit.credentials)
    assert ">own<" in text
    assert ">optional<" in text


def test_the_dashboard_shows_no_credential_value_and_no_way_to_set_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = tmp_path / "credstore"
    store.mkdir()
    values: dict[str, str] = {}
    for unit in UNITS:
        for credential in unit.credentials:
            value = f"secret-{credential.store}-value"
            values[credential.env_key] = value
            (store / credential.name).write_text(value, encoding="utf-8")
            monkeypatch.setenv(credential.env_key, value)
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(store))

    text = page(tmp_path, Units()).get("/", headers={HEADER: ME}).text

    assert 'class="credentials"' in text
    assert not [value for value in values.values() if value in text]
    assert "credstore" not in text
    assert not [
        credential.name
        for unit in UNITS
        for credential in unit.credentials
        if f'name="{credential.name}"' in text
    ]
