import re
from collections.abc import AsyncGenerator
from datetime import datetime, time
from pathlib import Path
from typing import Protocol

import pytest
from starlette.testclient import TestClient

from home_platform.addons import known
from home_platform.audit import FILENAME as AUDIT
from home_platform.audit import Audit
from home_platform.bus.contracts import Notification
from home_platform.journal.records import Entry, JournalError
from home_platform.notify.rules import FILENAME as RULES
from home_platform.profile import Profile
from home_platform.registry import Unit
from home_platform.sleep.enactor import Decision, Enactor
from home_platform.sleep.schedule import FILENAME, Change, Schedule, Weekday, Window, loaded
from home_platform.systemd import Observed
from home_platform.ui.api.common import Failure
from home_platform.ui.api.settings import Sleep
from home_platform.ui.app import build_app
from home_platform.ui.boots import Boots
from home_platform.ui.control import Controller
from home_platform.ui.identity import HEADER
from home_platform.ui.journal import Filter
from home_platform.ui.monitor import Monitor
from home_platform.ui.notifications import Notifications
from home_platform.ui.parts import Parts
from home_platform.ui.power import Power
from home_platform.ui.status import StatusBoard

REPO_ROOT = Path(__file__).resolve().parents[1]
ME = {HEADER: "michi@example.com"}
NIGHTS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
FRIDAY_NOON = datetime(2026, 10, 9, 12, 0)
FRIDAY_NIGHT = datetime(2026, 10, 9, 23, 30)
NOT_A_TIME = "half past the hour"
POWER = "/api/settings/power"


class NoJournal:
    async def newest(self, chosen: Filter) -> list[Entry]:
        return []

    async def older(self, before: str, chosen: Filter) -> list[Entry]:
        return []

    def follow(self, after: str | None, chosen: Filter) -> AsyncGenerator[list[Entry], None]:
        raise JournalError("no journal in this test")

    def archived(self) -> int:
        return 0


class NoUnits:
    registered: tuple[Unit, ...] = known().units

    async def observe(self) -> dict[str, Observed]:
        return {}

    async def act(self, unit: str, verb: str) -> tuple[int, str]:
        return 1, ""


class Unheard:
    async def notify(self, notification: Notification) -> None:
        return None


class Halts:
    def synchronised(self) -> bool:
        return True

    def intend(self, wakes: datetime) -> None:
        self.wakes = wakes

    def halt(self) -> None:
        self.halted = True

    def stay(self) -> None:
        self.stayed = True


def power(tmp_path: Path, awake: str = '"06:45"') -> Power:
    tmp_path.mkdir(parents=True, exist_ok=True)
    config = tmp_path / "config.toml"
    config.write_text(f"[sleep]\nawake_at = [{awake}]\n", encoding="utf-8")
    return Power(tmp_path / FILENAME, config)


def control(place: Power) -> Controller:
    return Controller(NoUnits(), Audit(place.state.parent / AUDIT), Unheard())


def client(place: Power) -> TestClient:
    return TestClient(
        build_app(
            Parts(
                StatusBoard(),
                NoJournal(),
                place,
                NoUnits(),
                control(place),
                Monitor(Profile.DEVELOPMENT),
                Notifications(place.state.parent / RULES),
                Boots(Profile.DEVELOPMENT),
            )
        ),
        follow_redirects=False,
    )


def nights(**values: object) -> dict[str, object]:
    return {"sleep": {"days": NIGHTS, "start": "23:00", "end": "06:30", **values}}


def shown(opened: TestClient, headers: dict[str, str] | None = None) -> Sleep:
    return Sleep.model_validate_json(opened.get(POWER, headers=headers).text)


class Answer(Protocol):
    @property
    def status_code(self) -> int: ...

    @property
    def text(self) -> str: ...


def refused(response: Answer) -> str:
    assert response.status_code in {403, 422}
    return Failure.model_validate_json(response.text).reason


def test_the_page_starts_with_no_window(tmp_path: Path) -> None:
    found = shown(client(power(tmp_path)))

    assert found.schedule == Schedule()
    assert found.next is None


def test_the_page_names_the_configured_awake_times(tmp_path: Path) -> None:
    found = shown(client(power(tmp_path, awake='"07:15", "18:00"')))

    assert found.awake_at == (time(7, 15), time(18, 0))


def test_a_saved_window_is_written_where_the_enactor_reads_it(tmp_path: Path) -> None:
    place = power(tmp_path)

    response = client(place).post(POWER, json=nights(days=["friday", "saturday"]), headers=ME)

    assert response.status_code == 200
    assert loaded(place.state) == Schedule(
        sleep=Window(days=(Weekday.FRIDAY, Weekday.SATURDAY), start=time(23, 0), end=time(6, 30))
    )


def test_the_window_the_panel_wrote_is_the_one_the_enactor_sleeps_on(tmp_path: Path) -> None:
    place = power(tmp_path)
    client(place).post(POWER, json=nights(), headers=ME)
    host = Halts()
    enactor = Enactor(
        Profile.PRODUCTION,
        place.state,
        place.config,
        host,
        tmp_path / "wakealarm",
        lambda: FRIDAY_NIGHT,
    )
    (tmp_path / "wakealarm").write_text("", encoding="ascii")

    assert enactor.tick() is Decision.SLEEPING


def test_a_saved_window_comes_back(tmp_path: Path) -> None:
    opened = client(power(tmp_path))
    opened.post(POWER, json=nights(days=["monday"], start="22:15", end="05:45"), headers=ME)

    assert shown(opened).schedule.sleep == Window(
        days=(Weekday.MONDAY,), start=time(22, 15), end=time(5, 45)
    )


def test_switching_it_off_writes_a_schedule_that_never_sleeps(tmp_path: Path) -> None:
    place = power(tmp_path)
    opened = client(place)
    opened.post(POWER, json=nights(), headers=ME)

    response = opened.post(POWER, json={"sleep": None}, headers=ME)

    assert response.status_code == 200
    assert loaded(place.state) == Schedule()
    assert shown(opened).next is None


def test_a_window_covering_an_awake_time_is_refused_with_a_readable_message(
    tmp_path: Path,
) -> None:
    place = power(tmp_path)

    reason = refused(client(place).post(POWER, json=nights(end="06:40"), headers=ME))

    assert "in effect at 06:45, when [sleep] awake_at keeps the Pi awake" in reason
    assert "10 minutes before" in reason
    assert loaded(place.state) == Schedule()


def test_a_window_clear_of_the_awake_time_by_the_whole_margin_is_accepted(tmp_path: Path) -> None:
    place = power(tmp_path)

    response = client(place).post(POWER, json=nights(end="06:35"), headers=ME)

    assert response.status_code == 200
    assert loaded(place.state) != Schedule()


def test_the_refusal_follows_the_configured_awake_times_and_not_a_fixed_one(
    tmp_path: Path,
) -> None:
    late = client(power(tmp_path / "late")).post(POWER, json=nights(), headers=ME)
    early = client(power(tmp_path / "early", awake='"18:00", "06:35"')).post(
        POWER, json=nights(), headers=ME
    )

    assert late.status_code == 200
    assert "in effect at 06:35," in refused(early)


def test_a_configuration_with_no_awake_times_accepts_any_window(tmp_path: Path) -> None:
    place = Power(tmp_path / FILENAME, tmp_path / "config.toml")
    (tmp_path / "config.toml").write_text("[general]\n", encoding="utf-8")
    opened = client(place)

    response = opened.post(POWER, json=nights(start="00:00", end="23:55"), headers=ME)

    assert response.status_code == 200
    assert shown(opened).awake_at == ()


def test_an_unusable_sleep_table_refuses_the_write(tmp_path: Path) -> None:
    place = Power(tmp_path / FILENAME, tmp_path / "config.toml")
    (tmp_path / "config.toml").write_text('[sleep]\nawake_at = ["noon"]\n', encoding="utf-8")

    reason = refused(client(place).post(POWER, json=nights(), headers=ME))

    assert "[sleep]" in reason
    assert not place.state.exists()


def test_a_configuration_that_cannot_be_read_says_so(tmp_path: Path) -> None:
    found = shown(client(Power(tmp_path / FILENAME, tmp_path / "config.toml")))

    assert found.awake_at is None
    assert found.unreadable is not None


def test_the_next_transition_is_the_window_opening(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = client(power(tmp_path))
    opened.post(POWER, json=nights(), headers=ME)
    monkeypatch.setattr("home_platform.ui.api.settings.now", lambda: FRIDAY_NOON)

    coming = shown(opened).next

    assert coming is not None
    assert (coming.change, coming.at) == (Change.SLEEP, datetime(2026, 10, 9, 23, 0))


def test_the_next_transition_is_the_window_closing_while_it_is_in_effect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened = client(power(tmp_path))
    opened.post(POWER, json=nights(), headers=ME)
    monkeypatch.setattr("home_platform.ui.api.settings.now", lambda: FRIDAY_NIGHT)

    coming = shown(opened).next

    assert coming is not None
    assert (coming.change, coming.at) == (Change.WAKE, datetime(2026, 10, 10, 6, 30))


@pytest.mark.parametrize("headers", [{}, {HEADER: "michi"}])
def test_a_write_without_a_well_formed_identity_is_refused(
    tmp_path: Path, headers: dict[str, str]
) -> None:
    place = power(tmp_path)

    reason = refused(client(place).post(POWER, json=nights(), headers=headers))

    assert reason == "no identity came with the request"
    assert not place.state.exists()


def test_the_controls_are_offered_only_with_an_identity(tmp_path: Path) -> None:
    opened = client(power(tmp_path))

    assert not shown(opened).controls
    assert shown(opened, ME).controls


@pytest.mark.parametrize(
    ("sent", "complaint"),
    [
        pytest.param({**nights(), "sleep_now": True}, "sleep_now", id="a field it does not take"),
        pytest.param(nights(days=[]), "days", id="a window naming no day"),
        pytest.param(nights(start=NOT_A_TIME), "start", id="a malformed time"),
        pytest.param(nights(end="23:00"), "less than 6 minutes", id="an empty window"),
        pytest.param(nights(end="23:05"), "less than 6 minutes", id="a window under six minutes"),
    ],
)
def test_a_window_this_page_does_not_accept_is_refused_without_echoing_it(
    tmp_path: Path, sent: dict[str, object], complaint: str
) -> None:
    place = power(tmp_path)

    reason = refused(client(place).post(POWER, json=sent, headers=ME))

    assert complaint in reason
    assert NOT_A_TIME not in reason
    assert not place.state.exists()


def test_this_feature_adds_no_bus_topic() -> None:
    topic = re.compile(r"home/[a-z{+#]")
    platform = REPO_ROOT / "src" / "home_platform"
    owned = (platform / "ui", platform / "sleep")
    found = {
        path.relative_to(REPO_ROOT).as_posix()
        for folder in owned
        for path in folder.rglob("*.py")
        if topic.search(path.read_text(encoding="utf-8"))
    }

    assert found == set()
