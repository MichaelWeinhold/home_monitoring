import sys
from pathlib import Path

import httpx
import pytest

from giveaway_agent import __main__ as cli
from giveaway_agent.auth import Authenticator

MAILBOX = "giveaways@outlook.example"
CONFIG = f"""[giveaways]
client_id = "00000000-0000-0000-0000-000000000000"
mailbox = "{MAILBOX}"
"""
REAL_CLIENT = httpx.Client


def me(request: httpx.Request) -> httpx.Response:
    assert request.url.path == "/v1.0/me"
    return httpx.Response(200, json={"mail": MAILBOX, "userPrincipalName": MAILBOX})


def faked(**_: object) -> httpx.Client:
    return REAL_CLIENT(transport=httpx.MockTransport(me))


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
