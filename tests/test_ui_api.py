import json
import re
import sqlite3
from base64 import b64encode
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError
from starlette.testclient import TestClient
from structlog.testing import capture_logs

from home_platform.addons import Addon, compose
from home_platform.audit import FILENAME, Audit, Result
from home_platform.bus.contracts import Notification
from home_platform.capabilities import CapabilityError
from home_platform.journal.markers import Marker
from home_platform.journal.records import Entry, Priority
from home_platform.notify.rules import FILENAME as RULES
from home_platform.notify.rules import Rule
from home_platform.profile import FRONTEND, Profile, layout
from home_platform.registry import Control, Outbound, Unit
from home_platform.systemd import Observed
from home_platform.ui.api import boots, logs, monitor, settings, status
from home_platform.ui.api.common import Failure, Strict
from home_platform.ui.app import build_app
from home_platform.ui.boots import Boots
from home_platform.ui.control import Controller
from home_platform.ui.frontend import Frontend, hashes, policy
from home_platform.ui.identity import HEADER
from home_platform.ui.journal import Filter
from home_platform.ui.monitor import Monitor
from home_platform.ui.notifications import Notifications
from home_platform.ui.parts import Parts
from home_platform.ui.power import Power
from home_platform.ui.status import StatusBoard

ME = "michi@example.com"
JSON = {"content-type": "application/json"}
SIGNED = {**JSON, HEADER: ME}
EXAMPLE_CONFIG = Path(__file__).resolve().parents[1] / "config.example.toml"
AGENT = Unit("sample.service", Control.FULL, Outbound.NONE)
REGISTERED = compose(("sample",), {"sample": Addon("sample", (AGENT,))}).units
AT = datetime(2026, 10, 1, 7, 30, tzinfo=UTC)
BOOT = "4bfd46c972254952940e0caecfefcba2"
BOOT_SCRIPT = """
				{
					__sveltekit_1rif57t = {
						base: new URL(".", location).pathname.slice(0, -1),
						version: "home-platform-ui"
					};

					const element = document.currentScript.parentElement;

					import("./_app/immutable/entry/start.DNuNA6-G.js").then(async (kit) => {
						kit.init(__sveltekit_1rif57t);
						const app = await import("./_app/immutable/entry/app.BPvBW_r3.js");
						kit.start(app, element, {
							node_ids: [0, 2],
							data: [null,null],
							form: null,
							error: null
						});
					});
				}
			"""
INDEX = f"""<!doctype html>
<html lang="en">
	<head>
		<meta charset="utf-8" />
		<link href="./_app/immutable/entry/start.DNuNA6-G.js" rel="modulepreload">
		<title>Home platform</title>
		<link href="./_app/immutable/assets/0.BSf6q9zX.css" rel="stylesheet">
	</head>
	<body data-sveltekit-preload-data="hover">
		<div class="contents"><main><h1>Home platform</h1></main>
			<script>{BOOT_SCRIPT}</script>
		</div>
	</body>
</html>
"""
LOGS = INDEX.replace("<h1>Home platform</h1>", "<h1>Logs</h1>").replace(
    "form: null", "form: undefined"
)
PAYLOADS: list[type[BaseModel]] = [
    Failure,
    status.Service,
    status.Secret,
    status.UnitRow,
    status.Status,
    status.UnitRequest,
    status.Done,
    logs.Line,
    logs.Lines,
    logs.Logs,
    logs.Window,
    monitor.Point,
    monitor.Gap,
    monitor.Curve,
    monitor.Dial,
    monitor.Dials,
    settings.Next,
    settings.Sleep,
    settings.Choice,
    settings.Notifying,
    boots.Span,
    boots.Run,
    boots.Runs,
]


def make_cursor(index: int) -> str:
    return f"s=a468490dd4e24a368a4e1319b6c4fa25;i={index:x};b={BOOT};m=1;t=2;x=3"


def entry(index: int) -> Entry:
    return Entry(
        cursor=make_cursor(index),
        at=AT,
        unit="platform-ui.service",
        priority=Priority.INFO,
        message=f"message {index}",
    )


class Journal:
    def __init__(self, batches: tuple[list[Entry], ...] = ()) -> None:
        self.batches = batches
        self.afters: list[str | None] = []

    async def newest(self, chosen: Filter) -> list[Entry]:
        return [entry(1), entry(2)]

    async def older(self, before: str, chosen: Filter) -> list[Entry]:
        return [entry(0)]

    def follow(self, after: str | None, chosen: Filter) -> AsyncGenerator[list[Entry], None]:
        self.afters.append(after)
        return self._follow()

    async def _follow(self) -> AsyncGenerator[list[Entry], None]:
        for batch in self.batches:
            yield batch

    def archived(self) -> int:
        return 0


class Units:
    registered: tuple[Unit, ...] = REGISTERED

    def __init__(self, present: bool = True) -> None:
        self.present = present
        self.acted: list[tuple[str, str]] = []

    async def observe(self) -> dict[str, Observed]:
        return {AGENT.name: Observed("loaded", "active", "running", 2, None)}

    async def act(self, unit: str, verb: str) -> tuple[int, str]:
        if not self.present:
            raise CapabilityError("systemd needs the Raspberry Pi")
        self.acted.append((unit, verb))
        return 0, ""


class Announcer:
    def __init__(self) -> None:
        self.sent: list[Notification] = []

    async def notify(self, notification: Notification) -> None:
        self.sent.append(notification)


class Unwritable(Audit):
    def __init__(self, location: Path, failing: str) -> None:
        super().__init__(location)
        self.failing = failing

    def request(self, login: str | None, unit: str, verb: str) -> int:
        if self.failing == "request":
            raise sqlite3.OperationalError("disk I/O error")
        return super().request(login, unit, verb)

    def outcome(self, request: int, result: Result, status: int | None, state: str) -> None:
        if self.failing == "outcome":
            raise sqlite3.OperationalError("disk I/O error")
        super().outcome(request, result, status, state)


def platform(
    tmp_path: Path,
    units: Units | None = None,
    audit: Audit | None = None,
    announcer: Announcer | None = None,
    journal: Journal | None = None,
) -> Parts:
    chosen = units or Units()
    return Parts(
        StatusBoard(),
        journal or Journal(),
        Power(tmp_path / "sleep-schedule.json", EXAMPLE_CONFIG),
        chosen,
        Controller(chosen, audit or Audit(tmp_path / FILENAME), announcer or Announcer()),
        Monitor(Profile.DEVELOPMENT),
        Notifications(tmp_path / RULES),
        Boots(Profile.DEVELOPMENT),
    )


def built(tmp_path: Path) -> Frontend:
    build = tmp_path / "build"
    (build / "_app" / "immutable" / "entry").mkdir(parents=True)
    (build / "index.html").write_text(INDEX, encoding="utf-8")
    (build / "logs.html").write_text(LOGS, encoding="utf-8")
    (build / "_app" / "immutable" / "entry" / "start.DNuNA6-G.js").write_text("export {}\n")
    (build / "_app" / "version.json").write_text('{"version":"home-platform-ui"}\n')
    frontend = Frontend.read(build)
    assert frontend is not None
    return frontend


def client(parts: Parts, frontend: Frontend | None = None) -> TestClient:
    return TestClient(build_app(parts, frontend), follow_redirects=False)


def boot_script_hash(page: str) -> str:
    [script] = re.findall(r"<script>(.*?)</script>", page, flags=re.DOTALL)
    return f"sha256-{b64encode(sha256(script.encode('utf-8')).digest()).decode('ascii')}"


@pytest.mark.parametrize("path", ["/", "/index.html", "/api/status", "/monitor", "/nowhere"])
def test_every_response_allows_the_boot_script_by_its_hash_and_nothing_inline(
    tmp_path: Path, path: str
) -> None:
    response = client(platform(tmp_path), built(tmp_path)).get(path)
    directives = [part.strip() for part in response.headers["content-security-policy"].split(";")]
    sources = " ".join(directives).split()

    assert "default-src 'self'" in directives
    assert [source for source in sources if "sha256-" in source] == [
        f"'{boot_script_hash(INDEX)}'",
        f"'{boot_script_hash(LOGS)}'",
    ]
    assert "'unsafe-inline'" not in sources
    assert "frame-ancestors 'none'" in directives
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_without_a_build_the_policy_names_no_script_and_nothing_is_mounted(
    tmp_path: Path,
) -> None:
    assert Frontend.read(tmp_path / "absent") is None

    app = client(platform(tmp_path))

    assert app.get("/api/status").headers["content-security-policy"] == (
        "default-src 'self'; frame-ancestors 'none'"
    )
    assert app.get("/index.html").status_code == 404


def test_a_page_in_a_folder_is_served_and_its_boot_script_hashed(tmp_path: Path) -> None:
    frontend = built(tmp_path)
    nested = INDEX.replace("<h1>Home platform</h1>", "<h1>Power</h1>").replace(
        "form: null", "form: nested"
    )
    (frontend.build / "settings").mkdir()
    (frontend.build / "settings" / "power.html").write_text(nested, encoding="utf-8")
    reread = Frontend.read(frontend.build)
    assert reread is not None

    response = client(platform(tmp_path), reread).get("/settings/power")

    assert response.status_code == 200
    assert "<h1>Power</h1></main>" in response.text
    assert f"'{boot_script_hash(nested)}'" in response.headers["content-security-policy"]


def test_the_hash_covers_inline_scripts_only() -> None:
    page = '<script src="./a.js"></script><script type="module">go()</script>'

    assert hashes(page) == (boot_script_hash("<script>go()</script>"),)


def test_the_build_is_served_with_its_hashed_files_cached_for_good(tmp_path: Path) -> None:
    app = client(platform(tmp_path), built(tmp_path))

    page = app.get("/index.html")
    hashed = app.get("/_app/immutable/entry/start.DNuNA6-G.js")
    versioned = app.get("/_app/version.json")

    assert page.status_code == 200
    assert page.headers["cache-control"] == "no-cache"
    assert hashed.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert versioned.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize(("path", "heading"), [("/", "Home platform"), ("/logs", "Logs")])
def test_the_build_serves_each_page_at_its_path(tmp_path: Path, path: str, heading: str) -> None:
    response = client(platform(tmp_path), built(tmp_path)).get(path)

    assert response.status_code == 200
    assert f"<h1>{heading}</h1></main>" in response.text


def test_a_path_with_neither_a_page_nor_a_file_is_not_found(tmp_path: Path) -> None:
    app = client(platform(tmp_path), built(tmp_path))

    assert app.get("/nowhere").status_code == 404
    assert app.get("/nowhere.js").status_code == 404


def test_the_build_is_found_through_the_profile() -> None:
    assert layout(Profile.PRODUCTION).frontend == FRONTEND
    assert layout(Profile.DEVELOPMENT).frontend == FRONTEND
    assert FRONTEND.parts[-2:] == ("frontend", "build")
    assert (FRONTEND.parent / "package.json").is_file()


@pytest.mark.parametrize("model", PAYLOADS)
def test_every_payload_refuses_a_field_it_does_not_name(model: type[BaseModel]) -> None:
    assert model.model_config.get("extra") == "forbid"
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        model.model_validate({"surplus": 1})


def test_every_payload_model_is_listed() -> None:
    def subclasses(base: type[BaseModel]) -> set[type[BaseModel]]:
        found = set(base.__subclasses__())
        return found.union(*(subclasses(each) for each in found))

    assert subclasses(Strict) == set(PAYLOADS)


def test_the_status_route_sends_units_and_instants_as_data(tmp_path: Path) -> None:
    response = client(platform(tmp_path)).get("/api/status", headers={HEADER: ME})
    found = status.Status.model_validate_json(response.text)
    [agent] = [row for row in found.units if row.name == AGENT.name]

    assert response.headers["content-type"] == "application/json"
    assert response.headers["cache-control"] == "no-store"
    assert found.controls
    assert (agent.active, agent.restarts, agent.reading) == ("active", 2, "running")
    assert agent.verbs == list(AGENT.verbs)


def test_the_status_route_names_each_units_credentials_and_never_a_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = tmp_path / "credstore"
    store.mkdir()
    values: list[str] = []
    for unit in REGISTERED:
        for credential in unit.credentials:
            value = f"secret-{credential.store}-value"
            values.append(value)
            (store / credential.name).write_text(value, encoding="utf-8")
            monkeypatch.setenv(credential.env_key, value)
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(store))

    response = client(platform(tmp_path)).get("/api/status", headers={HEADER: ME})
    found = status.Status.model_validate_json(response.text)

    assert {row.name: [secret.name for secret in row.credentials] for row in found.units} == {
        unit.name: [credential.name for credential in unit.credentials] for unit in REGISTERED
    }
    assert values
    assert not [value for value in values if value in response.text]
    assert "credstore" not in response.text


def test_the_log_route_pages_in_display_order_with_iso_instants(tmp_path: Path) -> None:
    response = client(platform(tmp_path)).get("/api/logs?order=newest")
    found = logs.Logs.model_validate_json(response.text)

    assert [row.cursor for row in found.rows] == [make_cursor(2), make_cursor(1)]
    assert found.after == make_cursor(2)
    assert json.loads(response.text)["rows"][0]["at"] == "2026-10-01T07:30:00Z"


def test_the_log_stream_names_each_event_by_its_last_journal_cursor(tmp_path: Path) -> None:
    journal = Journal(batches=([entry(3), entry(4)], [entry(5)]))
    app = client(platform(tmp_path, journal=journal))

    with app.stream("GET", "/api/logs/stream", headers={"Last-Event-ID": make_cursor(2)}) as sent:
        text = "".join(sent.iter_text())

    assert journal.afters == [make_cursor(2)]
    assert text.startswith("retry: 500\n\n")
    assert re.findall(r"^id: (.+)$", text, flags=re.MULTILINE) == [make_cursor(4), make_cursor(5)]
    [first, _] = re.findall(r"^data: (.+)$", text, flags=re.MULTILINE)
    assert [row.cursor for row in logs.Lines.model_validate_json(first).rows] == [
        make_cursor(3),
        make_cursor(4),
    ]


def test_the_around_route_answers_with_the_window_query(tmp_path: Path) -> None:
    response = client(platform(tmp_path)).get("/api/logs/around", params={"at": AT.isoformat()})

    assert response.status_code == 200
    assert logs.Window.model_validate_json(response.text).query == Filter.around(AT).query()


def test_the_monitor_and_boot_routes_answer_off_the_pi(tmp_path: Path) -> None:
    app = client(platform(tmp_path))

    gauges = monitor.Dials.model_validate_json(app.get("/api/monitor").text)
    curve = monitor.Curve.model_validate_json(app.get("/api/monitor/temperature?days=7").text)
    ran = boots.Runs.model_validate_json(app.get("/api/boots").text)

    assert all(dial.reading is None for dial in gauges.gauges)
    assert curve.span_seconds == 7 * 24 * 3600
    assert ran.rows == []
    assert ran.note
    assert app.get("/api/monitor/humidity").status_code == 404


def test_a_unit_action_answers_what_systemd_now_reads(tmp_path: Path) -> None:
    units = Units()
    response = client(platform(tmp_path, units)).post(
        "/api/units", json={"unit": AGENT.name, "verb": "restart"}, headers={HEADER: ME}
    )

    assert response.status_code == 200
    assert status.Done.model_validate_json(response.text).state == "active"
    assert units.acted == [(AGENT.name, "restart")]


@pytest.mark.parametrize(
    ("headers", "reason"),
    [
        (JSON, "no identity came with the request"),
        ({**SIGNED, "sec-fetch-site": "cross-site"}, "the request came from another site"),
    ],
)
def test_a_refused_unit_action_is_audited_and_answers_why(
    tmp_path: Path, headers: dict[str, str], reason: str
) -> None:
    units = Units()
    parts = platform(tmp_path, units)
    response = client(parts).post(
        "/api/units", content=json.dumps({"unit": AGENT.name, "verb": "stop"}), headers=headers
    )

    assert response.status_code == 403
    assert Failure.model_validate_json(response.text) == Failure(reason=reason, acted=False)
    assert parts.control.audit.recent()[0].result is Result.REFUSED
    assert units.acted == []


@pytest.mark.parametrize(
    ("body", "headers", "code"),
    [
        ('{"unit": "sample.service", "verb": "stop"}', {HEADER: ME}, 415),
        ("x" * 5000, SIGNED, 413),
        ('{"unit": "sample.service", "verb": "stop", "as": "root"}', SIGNED, 422),
        ('{"unit": "sample.service", "verb": "kill"}', SIGNED, 422),
        ('{"unit": "nothing.service", "verb": "stop"}', SIGNED, 422),
    ],
)
def test_a_malformed_unit_action_does_nothing_and_says_so(
    tmp_path: Path, body: str, headers: dict[str, str], code: int
) -> None:
    units = Units()
    response = client(platform(tmp_path, units)).post("/api/units", content=body, headers=headers)

    assert response.status_code == code
    assert not Failure.model_validate_json(response.text).acted
    assert units.acted == []


def test_a_missing_field_is_worded_without_the_body(tmp_path: Path) -> None:
    response = client(platform(tmp_path)).post(
        "/api/units", content='{"unit": "secret-value"}', headers=SIGNED
    )

    assert response.status_code == 422
    assert Failure.model_validate_json(response.text).reason == "verb: Field required"
    assert "secret-value" not in response.text


def test_an_unrecorded_request_runs_nothing(tmp_path: Path) -> None:
    units = Units()
    audit = Unwritable(tmp_path / FILENAME, "request")
    response = client(platform(tmp_path, units, audit)).post(
        "/api/units", json={"unit": AGENT.name, "verb": "stop"}, headers={HEADER: ME}
    )

    assert response.status_code == 500
    assert not Failure.model_validate_json(response.text).acted
    assert units.acted == []


def test_an_unrecorded_outcome_still_logs_announces_and_says_the_action_ran(
    tmp_path: Path,
) -> None:
    units = Units()
    announcer = Announcer()
    audit = Unwritable(tmp_path / FILENAME, "outcome")
    with capture_logs() as entries:
        response = client(platform(tmp_path, units, audit, announcer)).post(
            "/api/units", json={"unit": AGENT.name, "verb": "stop"}, headers={HEADER: ME}
        )

    assert response.status_code == 500
    assert Failure.model_validate_json(response.text).acted
    assert units.acted == [(AGENT.name, "stop")]
    assert [each for each in entries if each["event"] == Marker.UNIT_CONTROL]
    assert len(announcer.sent) == 1


def test_an_absent_systemd_is_a_conflict(tmp_path: Path) -> None:
    response = client(platform(tmp_path, Units(present=False))).post(
        "/api/units", json={"unit": AGENT.name, "verb": "stop"}, headers={HEADER: ME}
    )

    assert response.status_code == 409
    assert not Failure.model_validate_json(response.text).acted


def test_a_sleep_window_is_saved_and_answered(tmp_path: Path) -> None:
    window = {"days": ["friday"], "start": "22:00:00", "end": "23:30:00"}
    with capture_logs() as entries:
        response = client(platform(tmp_path)).post(
            "/api/settings/power", json={"sleep": window}, headers={HEADER: ME}
        )

    assert response.status_code == 200, response.text
    found = settings.Sleep.model_validate_json(response.text)
    assert found.schedule.sleep is not None
    assert found.next is not None
    assert (tmp_path / "sleep-schedule.json").is_file()
    assert [each for each in entries if each["event"] == Marker.SLEEP_SCHEDULE_SAVED]


def test_a_sleep_window_over_an_awake_time_is_refused_unsaved(tmp_path: Path) -> None:
    window = {"days": ["monday"], "start": "00:00:00", "end": "12:00:00"}
    response = client(platform(tmp_path)).post(
        "/api/settings/power", json={"sleep": window}, headers={HEADER: ME}
    )

    assert response.status_code == 422
    assert "in effect at 06:45" in Failure.model_validate_json(response.text).reason
    assert not (tmp_path / "sleep-schedule.json").exists()


@pytest.mark.parametrize("path", ["/api/settings/power", "/api/settings/notifications"])
def test_a_setting_without_an_identity_is_refused(tmp_path: Path, path: str) -> None:
    response = client(platform(tmp_path)).post(path, json={}, headers=JSON)

    assert response.status_code == 403
    assert Failure.model_validate_json(response.text).reason == "no identity came with the request"


def test_notification_rules_round_trip(tmp_path: Path) -> None:
    app = client(platform(tmp_path))
    current = settings.Notifying.model_validate_json(app.get("/api/settings/notifications").text)

    response = app.post(
        "/api/settings/notifications",
        json=current.rules.model_dump(mode="json"),
        headers={HEADER: ME},
    )

    assert not current.controls
    assert [choice.rule for choice in current.choices] == list(Rule)
    assert response.status_code == 200
    assert settings.Notifying.model_validate_json(response.text).rules == current.rules
    assert (tmp_path / RULES).is_file()


@pytest.mark.parametrize("path", ["/api/settings/power", "/api/settings/notifications"])
def test_a_setting_offers_its_controls_only_to_an_identity(tmp_path: Path, path: str) -> None:
    app = client(platform(tmp_path))

    assert app.get(path, headers={HEADER: ME}).json()["controls"] is True
    assert app.get(path).json()["controls"] is False


def test_an_unwritable_setting_says_nothing_changed(tmp_path: Path) -> None:
    (tmp_path / "blocked").write_text("a file where a directory must be")
    parts = platform(tmp_path)
    blocked = Parts(
        parts.board,
        parts.journal,
        parts.power,
        parts.units,
        parts.control,
        parts.monitor,
        Notifications(tmp_path / "blocked" / RULES),
        parts.boots,
    )
    app = client(blocked)

    response = app.post(
        "/api/settings/notifications",
        json=app.get("/api/settings/notifications").json()["rules"],
        headers={HEADER: ME},
    )

    assert response.status_code == 500
    assert Failure.model_validate_json(response.text) == Failure(
        reason=Failure.model_validate_json(response.text).reason, acted=False
    )
    assert "nothing changed" in Failure.model_validate_json(response.text).reason


def test_the_policy_quotes_each_hash() -> None:
    frontend = Frontend(Path("build"), ("sha256-abc",))

    assert policy(frontend) == (
        "default-src 'self'; script-src 'self' 'sha256-abc'; frame-ancestors 'none'"
    )
