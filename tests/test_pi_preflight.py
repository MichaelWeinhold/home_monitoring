from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path, PurePosixPath

import pytest

from home_platform.addons import installed
from pi_preflight import (
    CHECKS,
    DEPLOYED_FILES,
    FIREWALL_SECTION,
    HARDENING_SECTION,
    HOST_ENV,
    HOST_FILES,
    LAPTOP_SECTION,
    PI_SECTION,
    ROOT_ENV,
    SERVICE,
    SPLIT_SECTION,
    SUDO_SECTION,
    SYSTEM,
    HostFile,
    PreflightError,
    Result,
    barred,
    entry_points,
    main,
    owned,
    platform_units,
    scheduled,
)

HOST = "rp5"
ROOT = "/srv/home_monitoring"
ENTRY_POINT = f"{ROOT}/.venv/bin/briefing-agent"
UI_ENTRY_POINT = f"{ROOT}/.venv/bin/platform-ui"
NOTIFIER_ENTRY_POINT = f"{ROOT}/.venv/bin/platform-notifier"
SENTINEL_ENTRY_POINT = f"{ROOT}/.venv/bin/platform-sentinel"
METRICS_ENTRY_POINT = f"{ROOT}/.venv/bin/platform-metrics"
READINGS_ENTRY_POINT = f"{ROOT}/.venv/bin/platform-readings"
UPDATES_ENTRY_POINT = f"{ROOT}/.venv/bin/platform-updates"
WIFI_ENTRY_POINT = f"{ROOT}/.venv/bin/pi-wifi"
SLEEP_ENTRY_POINT = f"{ROOT}/.venv/bin/pi-sleep"
ARCHIVE_ENTRY_POINT = f"{ROOT}/.venv/bin/journal-archive"
ADDRESS = "192.168.178.42"
ADDON_UNITS = tuple(unit.name for addon in installed().values() for unit in addon.units)
ADDON_STARTED = [
    (unit.user, f"{ROOT}/.venv/bin/{unit.entry}")
    for addon in installed().values()
    for unit in addon.units
    if unit.user and unit.entry
]
SHOW_PROPERTIES = {"ActiveState", "SubState", "NRestarts", "ExecMainStartTimestamp"}
CONNECTION, UV, CHECKOUT, ACCOUNT, DEPLOYMENT, UNITS, DRIFT = range(7)
SERVICE_USER = "briefing"
AS_SERVICE = 'sudo -n -u "$user" test'
ASKABLE = 'sudo -n -u "$user" true'
BLANKET_ROOT = "sudo -n true"

CONFIG_REPLY = "hostname rasperypi5.local\nuser michi\nidentityfile ~/.ssh/id_ed25519_rpi\n"
UV_REPLY = "/home/michi/.local/bin/uv\nuv 0.10.8\n"
CHECKOUT_REPLY = "branch production\nhead a3bdc3a\ndirty 0\n"
ACCOUNT_REPLY = "writable /var/lib/briefing-agent\n"
INTERPRETER = "/opt/uv/python/cpython-3.12.13-linux-aarch64-gnu/bin/python3.12"
DEPLOYMENT_REPLY = f"interpreter {INTERPRETER}\n"
UNITS_REPLY = (
    "system running\n"
    "unit briefing-agent.service enabled active/running restarts=0 since=Tue 2026-09-30 07:00:01\n"
)


DIGEST = "873efecd" + "0" * 56
HOST_FILES_REPLY = "".join(f"match {file.installed} {DIGEST}  -\n" for file in HOST_FILES)
FIREWALL = HOST_FILES[0]
HARDENING = HOST_FILES[2]


def host_files_reply(status: str, file: HostFile) -> str:
    return "".join(
        f"match {other.installed} {DIGEST}  -\n"
        if other != file
        else f"{status} {file.installed}\n"
        for other in HOST_FILES
    )


class Ssh:
    def __init__(self, *replies: Result | str) -> None:
        self.replies = [
            reply if isinstance(reply, Result) else Result(0, reply, "") for reply in replies
        ]
        self.calls: list[list[str]] = []

    def __call__(self, argv: Sequence[str]) -> Result:
        self.calls.append(list(argv))
        return self.replies.pop(0) if self.replies else Result(0, "", "")

    @property
    def scripts(self) -> list[str]:
        return [call[-1] for call in self.calls if "BatchMode=yes" in call]


def resolver(hostname: str) -> str:
    return ADDRESS


def unreachable(hostname: str) -> str:
    raise PreflightError(
        f"{hostname} does not resolve from this machine — an mDNS name resolves at home only",
        LAPTOP_SECTION,
    )


def healthy(*replaced: Result | str) -> Ssh:
    replies: list[Result | str] = [
        CONFIG_REPLY,
        "",
        UV_REPLY,
        CHECKOUT_REPLY,
        ACCOUNT_REPLY,
        DEPLOYMENT_REPLY,
        UNITS_REPLY,
        HOST_FILES_REPLY,
    ]
    return Ssh(*replies[: len(replies) - len(replaced)], *replaced)


def run(ssh: Ssh, *arguments: str) -> int:
    return main(["pi_preflight", "--host", HOST, "--root", ROOT, *arguments], ssh, resolver)


def test_a_reachable_pi_passes_every_check(capsys: pytest.CaptureFixture[str]) -> None:
    ssh = healthy()

    assert run(ssh) == 0

    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == len(CHECKS)
    assert "/home/michi/.local/bin/uv" in lines[UV + 1]
    assert "reported, not judged" in lines[UNITS + 1]


def test_every_line_names_the_principal_whose_access_it_establishes(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ssh = healthy()

    assert run(ssh) == 0

    lines = capsys.readouterr().out.splitlines()
    assert [line.split()[2] for line in lines] == [
        "[operator]",
        "[operator]",
        "[operator]",
        "[operator]",
        f"[{SERVICE}]",
        f"[{SERVICE}]",
        f"[{SYSTEM}]",
        f"[{SYSTEM}]",
    ]


def test_a_failure_names_the_principal_as_well(capsys: pytest.CaptureFixture[str]) -> None:
    ssh = healthy(f"unreachable {SERVICE_USER}\n", UNITS_REPLY, HOST_FILES_REPLY)

    assert run(ssh) == 1
    assert f"FAIL [{SERVICE}]" in capsys.readouterr().err


def test_neither_input_has_a_default(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv(HOST_ENV, raising=False)
    monkeypatch.delenv(ROOT_ENV, raising=False)
    ssh = healthy()

    assert main(["pi_preflight"], ssh, resolver) == 2

    error = capsys.readouterr().err
    assert HOST_ENV in error
    assert ROOT_ENV in error
    assert LAPTOP_SECTION in error
    assert ssh.calls == []


def test_the_environment_supplies_both_inputs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(HOST_ENV, HOST)
    monkeypatch.setenv(ROOT_ENV, ROOT)
    ssh = healthy()

    assert main(["pi_preflight"], ssh, resolver) == 0
    assert ssh.calls[1][-2] == HOST
    assert ROOT in ssh.scripts[CHECKOUT]


def test_a_flag_beats_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(HOST_ENV, "another-pi")
    monkeypatch.setenv(ROOT_ENV, "/elsewhere")
    ssh = healthy()

    assert run(ssh) == 0
    assert ssh.calls[1][-2] == HOST
    assert ROOT in ssh.scripts[CHECKOUT]
    assert "/elsewhere" not in "".join(ssh.scripts)


def test_every_remote_call_refuses_an_unknown_host_key() -> None:
    ssh = healthy()

    run(ssh)

    assert len(ssh.scripts) == len(CHECKS) - 1
    for call in ssh.calls[1:]:
        assert "BatchMode=yes" in call
        assert "StrictHostKeyChecking=yes" in call
        assert "ConnectTimeout=5" in call


def test_a_hostname_that_does_not_resolve_stops_before_connecting(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ssh = healthy()

    assert main(["pi_preflight", "--host", HOST, "--root", ROOT], ssh, unreachable) == 1

    error = capsys.readouterr().err
    assert "mDNS" in error
    assert f'"{LAPTOP_SECTION}"' in error
    assert len(ssh.calls) == 1


def test_a_refused_connection_names_the_laptop_section(capsys: pytest.CaptureFixture[str]) -> None:
    ssh = Ssh(CONFIG_REPLY, Result(255, "", "Permission denied (publickey)."))

    assert run(ssh) == 1

    error = capsys.readouterr().err
    assert "Permission denied" in error
    assert f'"{LAPTOP_SECTION}"' in error


def test_uv_missing_from_the_non_interactive_path_fails(capsys: pytest.CaptureFixture[str]) -> None:
    ssh = Ssh(CONFIG_REPLY, "", Result(1, "", ""))

    assert run(ssh) == 1

    error = capsys.readouterr().err
    assert "minimal PATH" in error
    assert f'"{PI_SECTION}"' in error
    assert len(ssh.calls) == 3


def test_uv_is_reported_as_a_build_time_tool(capsys: pytest.CaptureFixture[str]) -> None:
    ssh = healthy()

    assert run(ssh) == 0
    line = capsys.readouterr().out.splitlines()[UV + 1]
    assert "run install.sh with PATH=/home/michi/.local/bin:$PATH" in line
    assert "nothing at runtime needs it" in line


@pytest.mark.parametrize(
    ("reply", "complaint"),
    [
        pytest.param("absent\n", "install.sh has never run", id="an absent checkout"),
        pytest.param("untracked\n", "not a git checkout", id="not a repository"),
        pytest.param(
            "branch main\nhead a3bdc3a\ndirty 0\n",
            "rather than production",
            id="another branch",
        ),
    ],
)
def test_a_checkout_that_is_not_production_fails(
    capsys: pytest.CaptureFixture[str], reply: str, complaint: str
) -> None:
    ssh = Ssh(CONFIG_REPLY, "", UV_REPLY, reply)

    assert run(ssh) == 1
    assert complaint in capsys.readouterr().err


def test_a_dirty_checkout_fails_before_anything_else_is_read(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ssh = Ssh(CONFIG_REPLY, "", UV_REPLY, "branch production\nhead a3bdc3a\ndirty 3\n")

    assert run(ssh) == 1
    assert "git pull fails halfway" in capsys.readouterr().err
    assert len(ssh.calls) == 4


def test_a_missing_service_account_names_it(capsys: pytest.CaptureFixture[str]) -> None:
    ssh = healthy(f"absent user {SERVICE_USER}\n", DEPLOYMENT_REPLY, UNITS_REPLY, HOST_FILES_REPLY)

    assert run(ssh) == 1

    error = capsys.readouterr().err
    assert f"user {SERVICE_USER}" in error


def test_a_state_directory_the_service_user_cannot_write_fails(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ssh = healthy(
        "unwritable briefing /var/lib/briefing-agent\n",
        DEPLOYMENT_REPLY,
        UNITS_REPLY,
        HOST_FILES_REPLY,
    )

    assert run(ssh) == 1

    error = capsys.readouterr().err
    assert "briefing /var/lib/briefing-agent" in error
    assert "cannot write its own state directory" in error
    assert f'"{SPLIT_SECTION}"' in error


def test_a_state_directory_not_yet_split_out_names_the_migration(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ssh = healthy("absent /var/lib/platform-ui\n", DEPLOYMENT_REPLY, UNITS_REPLY, HOST_FILES_REPLY)

    assert run(ssh) == 1

    error = capsys.readouterr().err
    assert "no /var/lib/platform-ui" in error
    assert f'"{SPLIT_SECTION}"' in error


def test_a_unit_user_inside_another_units_state_fails(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ssh = healthy(
        "exposed platform-ui /var/lib/briefing-agent\n",
        DEPLOYMENT_REPLY,
        UNITS_REPLY,
        HOST_FILES_REPLY,
    )

    assert run(ssh) == 1

    error = capsys.readouterr().err
    assert "platform-ui /var/lib/briefing-agent" in error
    assert "StateDirectoryMode=0750" in error


def test_every_state_directory_is_written_by_its_own_user() -> None:
    assert owned()[:5] == [
        ("platform-ui", "/var/lib/platform-ui"),
        ("platform-sentinel", "/var/lib/platform-sentinel"),
        ("platform-metrics", "/var/lib/platform-metrics"),
        ("pi-sleep", "/var/lib/pi-sleep"),
        ("platform-updates", "/var/lib/platform-updates"),
    ]
    assert owned()[5:] == [
        (unit.user, f"/var/lib/{unit.directory}")
        for addon in installed().values()
        for unit in addon.units
        if unit.state and unit.user
    ]


def test_a_timer_units_state_directory_may_wait_for_its_first_run(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ssh = healthy(
        "absent /var/lib/platform-updates\n", DEPLOYMENT_REPLY, UNITS_REPLY, HOST_FILES_REPLY
    )

    assert run(ssh) == 0

    printed = capsys.readouterr().out
    assert "/var/lib/platform-updates is made by its timer's first run" in printed


def test_only_a_timer_started_unit_may_lack_its_state_directory() -> None:
    assert scheduled() == frozenset({"/var/lib/platform-updates"})


def test_only_the_shared_edges_are_left_out_of_the_isolation_probe() -> None:
    probed = set(barred())

    assert ("platform-ui", "/var/lib/platform-metrics") not in probed
    assert ("platform-sentinel", "/var/lib/platform-ui") not in probed
    assert ("pi-sleep", "/var/lib/platform-ui") not in probed
    assert ("platform-ui", "/var/lib/pi-sleep") in probed
    assert ("platform-sentinel", "/var/lib/pi-sleep") in probed
    assert ("platform-updates", "/var/lib/platform-ui") in probed
    for owner, directory in owned():
        assert (owner, directory) not in probed


def test_the_isolation_probe_is_in_the_account_script() -> None:
    ssh = healthy()

    run(ssh)

    assert "platform-ui:/var/lib/pi-sleep" in ssh.scripts[ACCOUNT]
    assert "exposed" in ssh.scripts[ACCOUNT]


def test_a_root_the_service_user_cannot_traverse_fails(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ssh = healthy(f"unreachable {SERVICE_USER}\n", UNITS_REPLY, HOST_FILES_REPLY)

    assert run(ssh) == 1

    error = capsys.readouterr().err
    assert f"{SERVICE_USER} cannot traverse {ROOT}" in error
    assert "enabled and never start" in error
    assert "login user's home" in error


def test_an_unreadable_config_is_told_apart_from_a_missing_one(
    capsys: pytest.CaptureFixture[str],
) -> None:
    absent = healthy(f"absent {ROOT}/config.toml\n", UNITS_REPLY, HOST_FILES_REPLY)

    assert run(absent) == 1
    assert "holds no" in capsys.readouterr().err

    unreadable = healthy(
        f"unreadable platform-ui {ROOT}/config.toml\n", UNITS_REPLY, HOST_FILES_REPLY
    )

    assert run(unreadable) == 1

    error = capsys.readouterr().err
    assert f"platform-ui {ROOT}/config.toml: that user cannot use it" in error
    assert "existence is not enough" in error


def test_the_env_file_is_no_longer_a_deployed_file() -> None:
    assert ".env" not in DEPLOYED_FILES


def test_an_entry_point_the_service_user_cannot_execute_fails(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ssh = healthy(f"inexecutable {SERVICE_USER} {ENTRY_POINT}\n", UNITS_REPLY, HOST_FILES_REPLY)

    assert run(ssh) == 1
    assert f"{SERVICE_USER} {ENTRY_POINT}: that user cannot use it" in capsys.readouterr().err


def test_sudo_refused_without_a_password_is_unknown_rather_than_good(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ssh = healthy(f"unaskable {SERVICE_USER}\n", DEPLOYMENT_REPLY, UNITS_REPLY, HOST_FILES_REPLY)

    assert run(ssh) == 1

    error = capsys.readouterr().err
    assert "unknown rather than good" in error
    assert f"sudo -n -u {SERVICE_USER}" in error
    assert f'"{SUDO_SECTION}"' in error


def test_an_interpreter_the_service_user_cannot_execute_fails(
    capsys: pytest.CaptureFixture[str],
) -> None:
    unreachable_python = "/home/michi/.local/share/uv/python/bin/python3.12"
    ssh = healthy(
        f"interpreter {unreachable_python}\n"
        f"unreachable-interpreter {SERVICE_USER} {unreachable_python}\n",
        UNITS_REPLY,
        HOST_FILES_REPLY,
    )

    assert run(ssh) == 1

    error = capsys.readouterr().err
    assert unreachable_python in error
    assert "shebang" in error
    assert "203/EXEC" in error


def test_the_success_line_says_where_the_interpreter_is(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ssh = healthy()

    assert run(ssh) == 0
    assert INTERPRETER in capsys.readouterr().out.splitlines()[DEPLOYMENT + 1]


def test_the_interpreter_probed_is_the_one_the_environment_holds() -> None:
    ssh = healthy()

    run(ssh)

    assert f"readlink -f {ROOT}/.venv/bin/python" in ssh.scripts[DEPLOYMENT]


def test_the_askable_gate_asks_as_the_service_user_rather_than_for_blanket_root() -> None:
    ssh = healthy()

    run(ssh)

    for script in (ssh.scripts[ACCOUNT], ssh.scripts[DEPLOYMENT]):
        assert ASKABLE in script
        assert BLANKET_ROOT not in script


def test_the_service_user_checks_ask_the_kernel_as_that_user() -> None:
    ssh = healthy()

    run(ssh)

    assert AS_SERVICE in ssh.scripts[ACCOUNT]
    assert AS_SERVICE in ssh.scripts[DEPLOYMENT]
    assert AS_SERVICE not in ssh.scripts[CHECKOUT]


def test_the_entry_point_checked_is_the_one_the_unit_starts() -> None:
    ssh = healthy()

    run(ssh)

    started = [
        *ADDON_STARTED,
        ("journal-archive", ARCHIVE_ENTRY_POINT),
        ("pi-sleep", SLEEP_ENTRY_POINT),
        ("pi-wifi", WIFI_ENTRY_POINT),
        ("platform-metrics", METRICS_ENTRY_POINT),
        ("platform-notifier", NOTIFIER_ENTRY_POINT),
        ("platform-readings", READINGS_ENTRY_POINT),
        ("platform-sentinel", SENTINEL_ENTRY_POINT),
        ("platform-ui", UI_ENTRY_POINT),
        ("platform-updates", UPDATES_ENTRY_POINT),
    ]
    assert sorted(entry_points(PurePosixPath(ROOT))) == sorted(started)
    for user, entry in started:
        assert f"{user}:{entry}" in ssh.scripts[DEPLOYMENT]


def test_a_crash_looping_unit_is_reported_rather_than_judged(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ssh = healthy(
        "system degraded\nunit briefing-agent.service enabled active/running restarts=17 since=x\n",
        HOST_FILES_REPLY,
    )

    assert run(ssh) == 0

    line = capsys.readouterr().out.splitlines()[UNITS + 1]
    assert "degraded" in line
    assert "restarts=17" in line


def test_no_remote_script_can_print_a_secret() -> None:
    ssh = healthy()

    run(ssh)

    for script in ssh.scripts:
        words = re.findall(r"[\w./-]+", script)
        assert "cat" not in words
        assert "env" not in words
        assert re.findall(r"systemctl show(?! -p )", script) == []
        for properties in re.findall(r"systemctl show -p (\S+)", script):
            assert set(properties.split(",")) <= SHOW_PROPERTIES


def test_the_deployed_files_are_checked_for_permission_only() -> None:
    ssh = healthy()

    run(ssh)

    script = ssh.scripts[DEPLOYMENT]
    assert all(f"{ROOT}/{name}" in script for name in DEPLOYED_FILES)
    assert "-e" in script
    assert "-r" in script


def test_a_root_with_a_space_is_quoted() -> None:
    ssh = healthy()

    main(["pi_preflight", "--host", HOST, "--root", "/srv/home monitoring"], ssh, resolver)

    assert "'/srv/home monitoring'" in ssh.scripts[CHECKOUT]
    assert "'/srv/home monitoring'" in ssh.scripts[DEPLOYMENT]


def test_the_units_reported_are_the_ones_this_repository_ships() -> None:
    ssh = healthy()

    run(ssh)

    units = platform_units()
    assert [unit for unit in units if unit not in ADDON_UNITS] == [
        "journal-archive.service",
        "journal-snapshot.service",
        "journal-snapshot.timer",
        "pi-sleep.service",
        "pi-wifi.service",
        "pi-wifi.timer",
        "platform-metrics.service",
        "platform-notifier.service",
        "platform-readings.service",
        "platform-sentinel.service",
        "platform-ui.service",
        "platform-updates.service",
        "platform-updates.timer",
    ]
    assert set(ADDON_UNITS) <= set(units)
    assert all(unit in ssh.scripts[UNITS] for unit in units)


def test_ssh_absent_from_path_fails_the_first_check(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("shutil.which", lambda name: None)
    ssh = healthy()

    assert run(ssh) == 1
    assert "ssh is not on PATH" in capsys.readouterr().err
    assert ssh.calls == []


def test_hand_installed_files_equal_to_the_checkout_pass(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ssh = healthy()

    assert run(ssh) == 0

    line = capsys.readouterr().out.splitlines()[DRIFT + 1]
    assert line.startswith(f"{DRIFT + 2} ok   [{SYSTEM}]")
    assert all(f"{file.installed} 873efecd" in line for file in HOST_FILES)


def test_a_drifted_host_file_fails_and_names_its_section(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ssh = healthy(host_files_reply("drift", HARDENING))

    assert run(ssh) == 1

    error = capsys.readouterr().err
    assert f"FAIL [{SYSTEM}]" in error
    assert f"{HARDENING.installed} differs from {ROOT}/{HARDENING.tracked}" in error
    assert "re-install it by hand" in error
    assert "a revision where the change to it has been installed" in error
    assert f'"{HARDENING_SECTION}"' in error


@pytest.mark.parametrize(
    ("status", "complaint"),
    [
        pytest.param("absent", "is missing, so it cannot be compared", id="missing"),
        pytest.param("unreadable", "unreadable as the operator", id="unreadable"),
        pytest.param("untracked", "missing from the checkout", id="untracked"),
        pytest.param("garbled", "unknown rather than good", id="unexpected"),
    ],
)
def test_a_host_file_that_cannot_be_compared_fails(
    capsys: pytest.CaptureFixture[str], status: str, complaint: str
) -> None:
    ssh = healthy(host_files_reply(status, FIREWALL))

    assert run(ssh) == 1

    error = capsys.readouterr().err
    assert complaint in error
    assert FIREWALL.installed in error
    assert f'"{FIREWALL_SECTION}"' in error


def test_a_host_file_with_no_answer_fails_rather_than_passing(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ssh = healthy("")

    assert run(ssh) == 1
    assert "unknown rather than good" in capsys.readouterr().err


def test_the_host_files_are_hashed_against_the_checkout_without_sudo() -> None:
    ssh = healthy()

    run(ssh)

    script = ssh.scripts[DRIFT]
    assert "sudo" not in script
    assert "sha256sum" in script
    for file in HOST_FILES:
        assert f"{file.installed}:{ROOT}/{file.tracked}" in script


def test_every_host_file_is_tracked_in_this_repository() -> None:
    root = Path(__file__).resolve().parents[1]

    assert all((root / file.tracked).is_file() for file in HOST_FILES)
