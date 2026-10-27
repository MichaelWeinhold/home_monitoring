import subprocess

import pytest

from home_platform import clock
from home_platform.capabilities import CapabilityError
from home_platform.profile import Profile


def answering(stdout: str) -> object:
    def run(command: tuple[str, ...], **_: object) -> subprocess.CompletedProcess[str]:
        assert command == clock.SYNCHRONISED
        return subprocess.CompletedProcess(command, 0, stdout=stdout)

    return run


@pytest.mark.parametrize(("stdout", "expected"), [("yes\n", True), ("no\n", False), ("", False)])
def test_only_a_yes_is_synchronised(
    monkeypatch: pytest.MonkeyPatch, stdout: str, expected: bool
) -> None:
    monkeypatch.setattr(subprocess, "run", answering(stdout))

    assert clock.synchronised(Profile.PRODUCTION) is expected


def test_a_failed_timedatectl_is_reported_not_guessed(monkeypatch: pytest.MonkeyPatch) -> None:
    def failing(command: tuple[str, ...], **_: object) -> None:
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(subprocess, "run", failing)

    with pytest.raises(CapabilityError, match="timedatectl show"):
        clock.synchronised(Profile.PRODUCTION)


def test_systemd_is_a_capability_and_an_absent_one_raises() -> None:
    with pytest.raises(CapabilityError, match="needs the Raspberry Pi"):
        clock.synchronised(Profile.DEVELOPMENT)
