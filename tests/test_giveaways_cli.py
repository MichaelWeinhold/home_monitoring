import json
import sys
from argparse import Namespace
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from giveaway_agent import __main__ as cli
from giveaway_agent.auth import Authenticator
from giveaway_agent.graph import Graph
from giveaway_agent.plan import Category, Decision
from giveaway_agent.tracker import Tracker
from home_platform.config_file import GiveawaysTable

MAILBOX = "giveaways@outlook.example"
CONFIG = f"""[giveaways]
client_id = "00000000-0000-0000-0000-000000000000"
mailbox = "{MAILBOX}"
"""
REAL_CLIENT = httpx.Client


def me(request: httpx.Request) -> httpx.Response:
    assert request.url.path == "/v1.0/me"
    return httpx.Response(200, json={"mail": MAILBOX, "userPrincipalName": MAILBOX})


def faked_with(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    return REAL_CLIENT(transport=httpx.MockTransport(handler))


def faked(**_: object) -> httpx.Client:
    return faked_with(me)


def test_whoami_prints_the_mailbox_and_stops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "config.toml"
    config.write_text(CONFIG, encoding="utf-8")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("HOME_PLATFORM_PROFILE", raising=False)
    monkeypatch.setattr(sys, "argv", ["giveaways", "--config", str(config), "whoami"])
    monkeypatch.setattr(httpx, "Client", faked)
    monkeypatch.setattr(cli, "configure_logging", lambda *_: None)
    monkeypatch.setattr(Authenticator, "access_token", lambda _: "token")

    assert cli.main() == 0
    assert capsys.readouterr().out == f"mailbox     {MAILBOX}\n"


def one_message(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/v1.0/me/mailFolders":
        return httpx.Response(200, json={"value": [{"id": "kept", "displayName": "Kept"}]})
    assert request.url.path.endswith("/messages")
    body = {"value": [{"id": "m1", "receivedDateTime": "2026-11-01T10:00:00Z"}]}
    return httpx.Response(200, json=body)


@pytest.mark.parametrize(("folder", "count"), [("inbox", 1), ("JunkEmail", 1), ("Kept", 0)])
def test_fetch_returns_a_processed_message_from_the_inbox_and_junk_only(
    tmp_path: Path, folder: str, count: int
) -> None:
    tracker = Tracker(tmp_path)
    tracker.record(
        Decision(
            id="m1", subject="s", sender="a@shop.example", category=Category.OTHER, summary="k"
        ),
        datetime(2026, 11, 19, tzinfo=UTC),
    )
    table = GiveawaysTable(client_id="00000000-0000-0000-0000-000000000000", mailbox=MAILBOX)
    out = tmp_path / "input.json"

    graph = Graph(faked_with(one_message), lambda: "token")
    assert cli.fetch(graph, table, tracker, Namespace(folder=folder, out=out, limit=100)) == 0

    assert len(json.loads(out.read_text(encoding="utf-8"))["messages"]) == count
