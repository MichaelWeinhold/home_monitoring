from __future__ import annotations

import hashlib
import re
import shlex
from pathlib import Path

from home_platform.registry import UNITS

REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALL = REPO_ROOT / "deploy" / "systemd" / "install.sh"
SUDOERS = REPO_ROOT / "deploy" / "sudoers" / "020_briefing-deploy"
STEPS = REPO_ROOT / "docs" / "manual-steps" / "ssh-and-sudo.md"

CONTINUATION = re.compile(r"\\\n\s*")
ESCAPE = re.compile(r"\\(?=[:,=\\])")
ALIAS = re.compile(r"^Cmnd_Alias\s+(\w+)\s*=\s*(.+)$", re.MULTILINE)
SPEC = re.compile(r"^\S+\s+ALL=\(([\w-]+)\)\s+NOPASSWD:\s*(.+)$", re.MULTILINE)
AS_ROOT = re.compile(r"^[ \t]*sudo -n (?!-u\b)([^\n\\|]+)", re.MULTILINE)
AS_SERVICE = re.compile(r'^[ \t]*as_(?:service|user "\$\w+") (\S+)', re.MULTILINE)
UNGUARDED = re.compile(r"^[ \t]*sudo (?!-n\b)", re.MULTILINE)
CONSTANT = re.compile(r'^([A-Z_]+)="([^"$]*)"$', re.MULTILINE)
STAGE_DIR = re.compile(r'^STAGE_DIR="(.+)"$', re.MULTILINE)
RECORDED_SHA = re.compile(r"`sha256 ([0-9a-f]{8,64})`")
UNIT = "briefing-agent.service"
TRIGGERED = "pi-sleep.service"
INSTALLED = (
    "briefing-agent.service",
    "platform-ui.service",
    "platform-notifier.service",
    "platform-sentinel.service",
    "platform-metrics.service",
    "pi-sleep.service",
    "pi-sleep.timer",
    "pi-wifi.service",
    "pi-wifi.timer",
    "platform-updates.service",
    "platform-updates.timer",
    "journal-archive.service",
    "journal-snapshot.service",
    "journal-snapshot.timer",
    "home-monitoring.target",
)
UNRESOLVED = "$"
ACCOUNTS = sorted({unit.user for unit in UNITS if unit.user})
WAKEALARM = "/sys/class/rtc/rtc0/wakealarm"
POWER = frozenset(
    {
        "halt",
        "poweroff",
        "reboot",
        "shutdown",
        "kexec",
        "suspend",
        "hibernate",
        "hybrid-sleep",
        "suspend-then-hibernate",
    }
)


def block() -> str:
    return CONTINUATION.sub(" ", SUDOERS.read_text(encoding="utf-8"))


def allowlist() -> str:
    return ESCAPE.sub("", block())


def commands(text: str) -> dict[str, list[list[str]]]:
    return {
        name: [command.split() for command in body.split(",")] for name, body in ALIAS.findall(text)
    }


def granted(text: str, runas: str) -> list[list[str]]:
    aliases = commands(text)
    found: list[list[str]] = []
    for principal, body in SPEC.findall(text):
        if principal != runas:
            continue
        for name in (name.strip() for name in body.split(",")):
            found += [[Path(command[0]).name, *command[1:]] for command in aliases[name]]
    return found


def script() -> str:
    return INSTALL.read_text(encoding="utf-8")


def resolve(token: str, constants: dict[str, str]) -> str:
    for name, value in constants.items():
        token = token.replace(f"${name}", value)
    return token


def invocations(text: str) -> list[list[str]]:
    constants = dict(CONSTANT.findall(text))
    return [
        [resolve(token, constants) for token in shlex.split(command)]
        for command in AS_ROOT.findall(text)
    ]


def covers(allowed: list[str], used: list[str]) -> bool:
    if len(allowed) != len(used):
        return False
    return all(
        UNRESOLVED in token or token == expected
        for expected, token in zip(allowed, used, strict=True)
    )


def test_every_root_invocation_matches_an_allowlist_entry_argument_for_argument() -> None:
    allowed = granted(allowlist(), "root")
    used = invocations(script())

    assert used
    for command in used:
        assert any(covers(entry, command) for entry in allowed), (
            f"no allowlist entry matches: {shlex.join(command)}"
        )


def test_a_reordered_or_retargeted_invocation_is_refused() -> None:
    allowed = granted(allowlist(), "root")

    assert any(covers(entry, ["systemctl", "daemon-reload"]) for entry in allowed)
    assert not any(covers(entry, ["systemctl", "edit", UNIT]) for entry in allowed)
    assert not any(
        covers(
            entry, ["install", "-d", "-o", "briefing", "-m", "750", "-g", "briefing", "/x", "/y"]
        )
        for entry in allowed
    )
    assert not any(
        covers(entry, ["chmod", "750", "/home/michi/home_monitoring"]) for entry in allowed
    )


def test_every_service_user_verb_install_sh_uses_is_in_the_allowlist() -> None:
    used = set(AS_SERVICE.findall(script()))

    assert used
    for account in ACCOUNTS:
        allowed = {command[0] for command in granted(allowlist(), account)}
        assert used <= allowed, f"not allowed as {account}: {sorted(used - allowed)}"


def test_the_probes_are_allowed_as_every_unit_user_and_not_as_root() -> None:
    text = allowlist()

    assert len(ACCOUNTS) > 1
    for account in ACCOUNTS:
        assert ["true"] in granted(text, account)
        assert ["test"] in granted(text, account)
    assert not {"true", "test"} & {command[0] for command in granted(text, "root")}


def test_every_unit_user_can_be_created_and_joined_to_the_checkout_group() -> None:
    allowed = granted(allowlist(), "root")
    shell = ["--shell", "/usr/sbin/nologin"]

    assert ["groupadd", "--system", "home-platform"] in allowed
    for account in ACCOUNTS:
        created = ["useradd", "--system", "--user-group", "--no-create-home", *shell]
        assert [*created, "--groups", "home-platform", account] in allowed
        assert ["usermod", "--append", "--groups", "home-platform", account] in allowed


def test_install_sh_asks_for_no_password_it_cannot_answer() -> None:
    assert not UNGUARDED.findall(script())


def test_the_allowlist_pins_every_systemctl_verb_by_name() -> None:
    for command in commands(allowlist())["BRIEFING_CTL"]:
        assert not any("*" in token or "?" in token for token in command), command
        assert len(command) >= 2


def test_every_staged_file_is_the_path_the_allowlist_pins() -> None:
    directory = STAGE_DIR.search(script())
    assert directory is not None
    pinned = commands(allowlist())["BRIEFING_UNIT"]

    assert len(pinned) == len(INSTALLED)
    for name in INSTALLED:
        staged = f"{directory.group(1)}/{name}".removeprefix("$HOME/")
        sources = [entry[-2] for entry in pinned if entry[-1].endswith(f"/{name}")]

        assert len(sources) == 1, name
        assert sources[0].endswith(staged)
        assert not sources[0].startswith("/tmp/")
        assert not staged.startswith("/tmp/")


def test_the_colon_sudoers_reserves_is_escaped_in_the_tracked_file() -> None:
    raw = block()

    assert "/usr/bin/chown michi\\:briefing" in raw
    assert "/usr/bin/chown michi:briefing" not in raw
    assert ["chown", "michi:briefing", "/srv/home_monitoring/.env"] in granted(allowlist(), "root")


def test_the_wake_alarm_write_is_pinned_to_the_one_sysfs_path() -> None:
    allowed = granted(allowlist(), "root")

    assert ["tee", WAKEALARM] in allowed
    for command in allowed:
        assert command[0] != "tee" or command == ["tee", WAKEALARM], command
    assert "tee" not in {command[0] for command in granted(allowlist(), "briefing")}


def test_the_timer_is_controllable_and_the_unit_it_triggers_is_not() -> None:
    text = allowlist()
    allowed = granted(text, "root")

    assert ["systemctl", "reenable", "pi-sleep.timer"] in allowed
    assert ["systemctl", "start", "pi-sleep.timer"] in allowed
    for runas in ("root", *ACCOUNTS):
        for command in granted(text, runas):
            assert command[0] != "systemctl" or TRIGGERED not in command, (
                f"granted to {runas}: {shlex.join(command)} — starting it is a halt"
            )


def test_no_power_off_verb_is_in_the_allowlist() -> None:
    text = allowlist()

    for runas in ("root", *ACCOUNTS):
        for command in granted(text, runas):
            offending = POWER & set(command)
            assert not offending, f"granted to {runas}: {shlex.join(command)}"


def test_manual_steps_records_the_sha256_of_the_tracked_file() -> None:
    recorded = RECORDED_SHA.search(STEPS.read_text(encoding="utf-8"))
    digest = hashlib.sha256(SUDOERS.read_bytes()).hexdigest()

    assert recorded is not None, f"{STEPS.name} records no sha256 for {SUDOERS.name}"
    assert digest.startswith(recorded.group(1)), (
        f"{SUDOERS.name} hashes to {digest} and {STEPS.name} records "
        f"{recorded.group(1)} as installed — re-install it on the Pi, or the file here "
        "is not the file the host runs"
    )


def test_manual_steps_points_at_the_file_and_does_not_carry_it() -> None:
    text = STEPS.read_text(encoding="utf-8")

    assert "Cmnd_Alias BRIEFING_" not in text
    assert SUDOERS.relative_to(REPO_ROOT).as_posix() in text


def test_the_broker_files_are_installed_from_the_stage_directory() -> None:
    directory = STAGE_DIR.search(script())
    assert directory is not None
    stage = directory.group(1).removeprefix("$HOME/")
    copies = [
        command
        for command in commands(allowlist())["BRIEFING_BROKER"]
        if "install" in command[0] and "-C" in command
    ]

    assert [command[1:] for command in copies] == [
        [
            "-C",
            "-v",
            "-o",
            "root",
            "-g",
            "mosquitto",
            "-m",
            "640",
            f"/home/michi/{stage}/mosquitto.acl",
            "/etc/mosquitto/acl",
        ],
        [
            "-C",
            "-v",
            "-o",
            "root",
            "-g",
            "root",
            "-m",
            "644",
            f"/home/michi/{stage}/mosquitto-hardening.conf",
            "/etc/systemd/system/mosquitto.service.d/hardening.conf",
        ],
        [
            "-C",
            "-v",
            "-o",
            "root",
            "-g",
            "root",
            "-m",
            "644",
            f"/home/michi/{stage}/mosquitto-log.conf",
            "/etc/mosquitto/conf.d/log.conf",
        ],
    ]


def test_the_journal_archive_is_never_stopped_or_restarted() -> None:
    text = allowlist()

    for runas in ("root", *ACCOUNTS):
        for command in granted(text, runas):
            if command[0] == "systemctl" and "journal-archive.service" in command:
                assert command[1] not in {"stop", "restart"}, (
                    f"granted to {runas}: {shlex.join(command)} — it archives mid-boot"
                )
    assert ["systemctl", "reenable", "journal-archive.service"] in granted(text, "root")


def test_the_broker_may_be_reloaded_or_restarted_and_never_stopped() -> None:
    text = allowlist()

    for runas in ("root", *ACCOUNTS):
        for command in granted(text, runas):
            if command[0] == "systemctl" and "mosquitto.service" in command:
                assert command[1] in {"reload", "restart"}, command
    assert ["systemctl", "reload", "mosquitto.service"] in granted(text, "root")
    assert ["systemctl", "restart", "mosquitto.service"] in granted(text, "root")
