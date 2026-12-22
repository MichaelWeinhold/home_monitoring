import subprocess

import pytest

from home_platform.capabilities import Capability, CapabilityError
from home_platform.commands import TIMEOUT, CommandError, ask
from home_platform.profile import Profile


def completed(status: int, seen: dict[str, object]) -> object:
    def run(command: tuple[str, ...], **options: object) -> subprocess.CompletedProcess[str]:
        seen.update(options)
        if options["check"] and status:
            raise subprocess.CalledProcessError(status, command, stderr="it went wrong\n")
        return subprocess.CompletedProcess(command, status, stdout="the answer\n")

    return run


def test_a_command_that_fails_is_a_capability_error_carrying_its_stderr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(subprocess, "run", completed(1, {}))

    with pytest.raises(CommandError, match="it went wrong") as raised:
        ask(Profile.PRODUCTION, ("tool",))

    assert isinstance(raised.value, CapabilityError)


def test_an_unchecked_command_returns_its_output_whatever_its_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, object] = {}
    monkeypatch.setattr(subprocess, "run", completed(1, seen))

    assert ask(Profile.PRODUCTION, ("tool",), checked=False) == "the answer\n"
    assert seen["check"] is False


def test_the_timeout_is_the_callers_and_defaults_to_the_platforms(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, object] = {}
    monkeypatch.setattr(subprocess, "run", completed(0, seen))

    ask(Profile.PRODUCTION, ("tool",))
    assert seen["timeout"] == TIMEOUT
    ask(Profile.PRODUCTION, ("tool",), timeout=60.0)
    assert seen["timeout"] == 60.0


def test_an_absent_capability_raises_before_anything_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, object] = {}
    monkeypatch.setattr(subprocess, "run", completed(0, seen))

    with pytest.raises(CapabilityError) as raised:
        ask(Profile.DEVELOPMENT, ("tool",), Capability.NETWORK)

    assert not isinstance(raised.value, CommandError)
    assert seen == {}
