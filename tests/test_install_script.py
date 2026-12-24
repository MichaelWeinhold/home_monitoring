from __future__ import annotations

import re
import shutil
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path

import pytest

from briefing_agent.addon import UNIT as AGENT
from home_platform.addons import installed, known, plan
from home_platform.profile import Profile, layout
from home_platform.registry import CORE

DEPLOY = Path(__file__).resolve().parents[1] / "deploy" / "systemd"
SCRIPT = DEPLOY / "install.sh"
UNIT = DEPLOY / "briefing-agent.service"
UI_UNIT = DEPLOY / "platform-ui.service"
NOTIFIER_UNIT = DEPLOY / "platform-notifier.service"
SENTINEL_UNIT = DEPLOY / "platform-sentinel.service"
METRICS_UNIT = DEPLOY / "platform-metrics.service"
SLEEP_UNIT = DEPLOY / "pi-sleep.service"
WIFI_UNIT = DEPLOY / "pi-wifi.service"
WIFI_TIMER = DEPLOY / "pi-wifi.timer"
UPDATES_UNIT = DEPLOY / "platform-updates.service"
UPDATES_TIMER = DEPLOY / "platform-updates.timer"
ARCHIVE_UNIT = DEPLOY / "journal-archive.service"
SNAPSHOT_UNIT = DEPLOY / "journal-snapshot.service"
SNAPSHOT_TIMER = DEPLOY / "journal-snapshot.timer"
TARGET = DEPLOY / "home-monitoring.target"
BROKER_LOG = DEPLOY.parent / "mosquitto" / "log.conf"
SERVICES = tuple(sorted(DEPLOY.glob("*.service")))
TIMERS = tuple(sorted(DEPLOY.glob("*.timer")))
TRIGGERED = (WIFI_UNIT.name, UPDATES_UNIT.name, SNAPSHOT_UNIT.name)
STOPPED = (ARCHIVE_UNIT.name,)
INSTALLED = (*(DEPLOY / unit.name for unit in known().units if unit.shipped), TARGET)
LONG_RUNNING = (UNIT, UI_UNIT, NOTIFIER_UNIT, SENTINEL_UNIT, METRICS_UNIT, SLEEP_UNIT)
PAIRS = (
    (WIFI_UNIT, WIFI_TIMER),
    (UPDATES_UNIT, UPDATES_TIMER),
    (SNAPSHOT_UNIT, SNAPSHOT_TIMER),
)
PLACEHOLDER = re.compile(r"__[A-Z_]+__")
STAGED = re.compile(r'^\s*sed .*>"(\$\w+)"$', re.MULTILINE)
CONSTANT = re.compile(r'^([A-Z_]+)="([^"$]*)"$', re.MULTILINE)
LOOP = re.compile(r"^for name in \$\(units([\w -]*)\); do\n(.*?)^done$", re.MULTILINE | re.DOTALL)
KINDS = ("restart", "restart-last", "start", "start-once", "triggered")
SCRIPTS = tomllib.loads((DEPLOY.parents[1] / "pyproject.toml").read_text(encoding="utf-8"))[
    "project"
]["scripts"]
SWAP = (
    '    if [ "$name" = "$UI_UNIT" ] && [ "$UI_NEXT" != "$SERVED_UI" ]; then\n'
    "        swap_frontend\n"
    "    fi\n"
    '    sudo -n systemctl restart "$name" || not_ready "$name"\n'
)
CONFINEMENT = (
    "NoNewPrivileges=yes",
    "ProtectSystem=strict",
    "ProtectHome=yes",
    "PrivateTmp=yes",
    "CapabilityBoundingSet=",
)


@pytest.fixture(scope="module")
def script() -> str:
    return SCRIPT.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def services() -> dict[str, str]:
    return {path.name: path.read_text(encoding="utf-8") for path in SERVICES}


def unit_name(path: Path) -> str:
    return path.name


def named(script: str, variable: str) -> str:
    constants: dict[str, str] = dict(CONSTANT.findall(script))
    return constants[variable]


@dataclass(frozen=True, slots=True)
class Listed:
    name: str
    user: str | None
    directive: str | None
    entry: str | None
    kind: str


def listed() -> list[Listed]:
    rows: list[Listed] = []
    for line in plan(tuple(installed())).lines:
        if not line.startswith("unit "):
            continue
        _, name, user, start, kind, _ = line.split()
        directive, _, entry = start.partition("=")
        rows.append(
            Listed(
                name,
                None if user == "-" else user,
                None if start == "-" else directive,
                None if start == "-" else entry,
                kind,
            )
        )
    return rows


def kind_of(path: Path) -> str:
    [kind] = [row.kind for row in listed() if row.name == path.name]
    return kind


def selected(script: str, line: str) -> set[str]:
    kinds: set[str] = set()
    for chosen, body in LOOP.findall(script):
        if line in body:
            kinds |= set(chosen.split()) or set(KINDS)
    return kinds


def test_the_units_come_from_the_plan_and_not_from_a_list_in_the_script(script: str) -> None:
    planned = script.index('--config "$ROOT/config.toml" install-plan)"')

    assert "UNITS=(\n" not in script
    assert (
        '"$UV" run --project "$ROOT" --frozen --isolated --no-dev --all-packages python -m '
        "home_platform" in script
    )
    assert script.index('export UV_PYTHON_INSTALL_DIR="$PYTHON_DIR"') < planned
    assert planned < script.index("for user in $(unit_users); do")
    assert planned < script.index("build_frontend\n")


def test_the_plan_lists_the_registrys_shipped_units_with_their_users() -> None:
    rows = listed()
    shipped = {unit.name: unit.user for unit in known().units if unit.shipped}

    assert len(rows) == len({row.name for row in rows})
    assert {row.name: row.user for row in rows} == shipped
    for row in rows:
        assert row.kind in KINDS, row.name
        assert (row.entry is None) is (row.user is None), row.name
        if row.entry is not None:
            assert row.entry in SCRIPTS, row.name


def test_every_unit_constant_the_script_keeps_names_a_listed_unit_and_user(script: str) -> None:
    rows = listed()
    units = {name for name in dict(CONSTANT.findall(script)) if name.endswith(("_UNIT", "_TIMER"))}
    users = {name for name in dict(CONSTANT.findall(script)) if name.endswith("_USER")}

    assert units
    for variable in units - {"BROKER_UNIT", "SYSTEMD_DIR"}:
        assert named(script, variable) in {row.name for row in rows}, variable
    for variable in users:
        assert named(script, variable) in {row.user for row in rows}, variable


def test_what_the_list_enables_is_what_carries_an_install_section(script: str) -> None:
    enabled = named(script, "ENABLED_KINDS").split()

    assert sorted(enabled) == sorted(set(KINDS) - {"triggered"})
    for row in listed():
        body = (DEPLOY / row.name).read_text(encoding="utf-8")
        assert ("[Install]" in body.splitlines()) is (row.kind in enabled), row.name


def test_the_script_parses() -> None:
    bash = shutil.which("bash")
    assert bash is not None
    assert subprocess.run([bash, "-n", str(SCRIPT)], check=False).returncode == 0


def test_every_placeholder_in_every_installed_file_is_substituted(script: str) -> None:
    for path in INSTALLED:
        for placeholder in sorted(set(PLACEHOLDER.findall(path.read_text(encoding="utf-8")))):
            assert f"s|{placeholder}|" in script, path.name


def test_the_placeholder_guard_reads_the_file_sed_writes(script: str) -> None:
    written = STAGED.search(script)
    assert written is not None
    staged = written.group(1)

    assert f"grep -qE '__[A-Z_]+__' \"{staged}\"" in script
    assert f'rm -f "{staged}"' in script


def test_nothing_is_staged_in_tmp(script: str) -> None:
    assert "/tmp" not in script


def test_the_entry_point_it_demands_is_the_one_that_unit_starts(script: str) -> None:
    demanded = [row for row in listed() if row.entry is not None]

    assert 'grep -q "^${exec%%=*}=__ROOT__/.venv/bin/${exec#*=} " "$HERE/$name"' in script
    assert {row.name for row in demanded} == {path.name for path in SERVICES}
    for row in demanded:
        body = (DEPLOY / row.name).read_text(encoding="utf-8").splitlines()
        line = f"{row.directive}=__ROOT__/.venv/bin/{row.entry} "
        assert any(setting.startswith(line) for setting in body), row.name


def test_the_profile_line_it_demands_is_the_one_every_unit_sets(
    script: str, services: dict[str, str]
) -> None:
    demanded = re.search(r'grep -qx "(Environment=\S+)"', script)
    assert demanded is not None
    for name, body in services.items():
        assert demanded.group(1) in body.splitlines(), name


def test_nothing_outside_the_checkout_is_chmodded_or_chowned_but_the_archive_once(
    script: str,
) -> None:
    for command in re.findall(r"sudo -n (?:chmod|chown|chgrp) [^\n]*?(\S+)(?: \\)?$", script, re.M):
        assert command.startswith(('"$ROOT', '"$JOURNAL_DIR"')), command
    walks = re.findall(r"sudo -n chown -R [^\n]*", script)
    assert walks == ['sudo -n chown -R "$ARCHIVE_USER" "$JOURNAL_DIR" \\']


def test_the_archive_is_handed_over_only_while_root_owns_it(script: str) -> None:
    guard = script.index('if [ -d "$JOURNAL_DIR" ] && [ "$(stat -c %U "$JOURNAL_DIR")" = root ]')
    walk = script.index('sudo -n chown -R "$ARCHIVE_USER" "$JOURNAL_DIR"')
    made = script.index('sudo -n install -d -o "$ARCHIVE_USER" -g "$JOURNAL_GROUP"')

    assert guard < walk < made
    assert named(script, "ARCHIVE_USER") == "journal-archive"


def test_a_login_home_is_refused_before_any_mode_is_changed(script: str) -> None:
    assert script.index('is_login_home "$ROOT"') < script.index('sudo -n chmod 750 "$ROOT"')
    assert "will not widen one" in script


def test_the_checkout_group_and_mode_are_set_before_they_are_tested(script: str) -> None:
    assert script.index('sudo -n chmod 750 "$ROOT"') < script.index('if ! as_probe test -x "$ROOT"')
    assert script.index('sudo -n chgrp "$CHECKOUT_GROUP" "$ROOT"') < script.index(
        'if ! as_probe test -x "$ROOT"'
    )


def test_the_checkout_is_proven_readable_as_a_core_unit_user(script: str) -> None:
    probe = named(script, "PROBE_USER")

    assert probe in {unit.user for unit in CORE.units}
    assert 'sudo -n -u "$PROBE_USER" "$@"' in script
    assert 'if ! as_probe test -r "$ROOT/config.toml"' in script


def test_a_parent_it_cannot_repair_is_named_rather_than_opened(script: str) -> None:
    assert "first_unreachable" in script
    assert "refuses to widen anything" in script


def test_the_service_account_is_created_without_a_home_or_a_shell(script: str) -> None:
    created = re.search(r"sudo -n useradd ([^\n]*)", script)
    assert created is not None
    assert "--system" in created.group(1)
    assert "--no-create-home" in created.group(1)
    assert "--shell" in created.group(1)


def test_the_interpreter_is_checked_and_not_only_the_console_script(script: str) -> None:
    assert 'readlink -f "$VENV_PYTHON"' in script
    sync = script.index('"$UV" sync')
    assert script.index('rm -rf "$ROOT/.venv"') < sync
    assert sync < script.rindex('as_user "$user" test -x "$INTERPRETER"')


def test_a_managed_interpreter_is_installed_outside_any_home(script: str) -> None:
    directory = re.search(r'^PYTHON_DIR="([^"]+)"', script, re.MULTILINE)
    assert directory is not None
    assert not directory.group(1).startswith("/home")
    assert 'export UV_PYTHON_INSTALL_DIR="$PYTHON_DIR"' in script
    assert script.index("export UV_PYTHON_INSTALL_DIR") < script.index('"$UV" sync')


def test_only_the_environment_and_the_frontend_builds_own_directories_are_removed(
    script: str,
) -> None:
    removed = {target for line in re.findall(r"rm -rf ([^\n]+)", script) for target in line.split()}

    assert removed == {
        '"$ROOT/.venv"',
        '"$fetch"',
        '"$NODE_HOME"',
        '"$UI_WORK"',
        '"$SERVED_UI.new"',
        '"$SERVED_UI.old"',
        '"$old"',
    }


def test_the_env_file_is_neither_required_nor_read(script: str) -> None:
    assert "--env-file" not in script
    assert re.findall(r'"\$ROOT/\.env"', script) == ['"$ROOT/.env"']
    assert '[ -e "$ROOT/.env" ]' in script


def test_the_broker_configuration_is_checked_under_the_production_profile(script: str) -> None:
    checked = re.search(
        r"HOME_PLATFORM_PROFILE=production [^\n]*python -m home_platform\.bus", script
    )
    assert checked is not None
    assert '--config "$ROOT/config.toml" check-config || fail "the broker' in script


def test_the_configuration_is_checked_before_any_unit_is_installed(script: str) -> None:
    assert script.index("python -m home_platform.bus") < script.index("systemctl reenable")


def test_every_table_is_held_to_an_owner_before_any_part_reads_its_own(script: str) -> None:
    owners = re.search(
        r"HOME_PLATFORM_PROFILE=production [^\n]*python -m home_platform \\\n"
        r'    --config "\$ROOT/config\.toml" check-config \|\| fail',
        script,
    )
    assert owners is not None
    assert script.index('"$UV" sync --project') < owners.start()
    assert owners.start() < script.index('CHECKED=" "')


def test_every_unit_file_in_the_deploy_directory_is_installed(script: str) -> None:
    present = {
        path.name for path in DEPLOY.iterdir() if path.suffix in (".service", ".target", ".timer")
    }
    installed = {row.name for row in listed()} | {named(script, "TARGET")}

    assert present == {path.name for path in INSTALLED}
    assert installed == present
    assert selected(
        script,
        'sudo -n install -o root -g root -m 644 "$STAGE_DIR/$name" "$SYSTEMD_DIR/$name"',
    ) == set(KINDS)
    assert (
        'sudo -n install -o root -g root -m 644 "$STAGED_TARGET" "$SYSTEMD_DIR/$TARGET"' in script
    )
    assert named(script, "SYSTEMD_DIR") == "/etc/systemd/system"


def test_the_units_are_reenabled_so_a_moved_unit_drops_its_old_symlink(script: str) -> None:
    reenabled = re.findall(r'sudo -n systemctl reenable "\$(\w+)"', script)

    assert reenabled == ["TARGET", "name"]
    assert 'ENABLED_UNITS=($(units $ENABLED_KINDS))\nfor name in "${ENABLED_UNITS[@]}"; do\n' in (
        script
    )
    assert not re.search(r'sudo -n systemctl enable "', script)


def test_the_target_wants_every_unit_and_nothing_wants_multi_user_twice(script: str) -> None:
    target = named(script, "TARGET")
    for path in SERVICES + TIMERS:
        body = path.read_text(encoding="utf-8")
        partof = f"PartOf={target}" in body.splitlines()
        assert partof is (path.name not in STOPPED), path.name
        assert "WantedBy=multi-user.target" not in body, path.name
        if path.name in TRIGGERED:
            assert "[Install]" not in body, path.name
        else:
            assert f"WantedBy={target}" in body.splitlines(), path.name
    assert "WantedBy=multi-user.target" in TARGET.read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize(("unit", "timer"), PAIRS, ids=lambda path: path.name)
def test_a_timer_triggered_unit_is_never_enabled(unit: Path, timer: Path) -> None:
    body = unit.read_text(encoding="utf-8")

    assert f"Unit={unit.name}" in timer.read_text(encoding="utf-8").splitlines()
    assert "[Install]" not in body
    assert "Type=oneshot" in body.splitlines()


def test_the_sleep_tick_and_the_update_check_each_run_as_their_own_user(script: str) -> None:
    assert "User=pi-sleep" in SLEEP_UNIT.read_text(encoding="utf-8").splitlines()
    assert named(script, "SLEEP_USER") == "pi-sleep"
    assert 'grep -qx "User=$SLEEP_USER" "$HERE/$SLEEP_UNIT"' in script
    assert "User=platform-updates" in UPDATES_UNIT.read_text(encoding="utf-8").splitlines()
    assert 'grep -qx "User=$UPDATES_USER" "$HERE/$UPDATES_UNIT"' in script


def test_every_entry_point_is_tested_as_the_user_its_unit_runs_as(script: str) -> None:
    loop = script[script.index('PROBED=" "') : script.index('if [ -d "$JOURNAL_DIR" ]')]

    assert 'for record in "${UNITS[@]}"; do\n    read -r _ user exec _ _ <<<"$record"' in loop
    assert 'entry="$BIN/${exec#*=}"' in loop
    assert 'as_user "$user" test -x "$entry"' in loop
    assert 'as_user "$user" test -x "$INTERPRETER"' in loop
    assert '\nBIN="$ROOT/.venv/bin"\n' in script
    for row in listed():
        if row.entry is not None:
            body = (DEPLOY / row.name).read_text(encoding="utf-8").splitlines()
            assert f"User={row.user}" in body, row.name


def test_the_update_check_declares_nothing_writable() -> None:
    writable = [
        line.removeprefix("ReadWritePaths=")
        for line in UPDATES_UNIT.read_text(encoding="utf-8").splitlines()
        if line.startswith("ReadWritePaths=")
    ]

    assert writable == [""]


def test_the_agent_may_write_exactly_the_directory_systemd_makes_for_it(script: str) -> None:
    lines = UNIT.read_text(encoding="utf-8").splitlines()

    assert "ReadWritePaths=" in lines
    assert f"StateDirectory={layout(Profile.PRODUCTION).state(AGENT).name}" in lines
    assert "STATE_DIR" not in script


def test_a_turned_off_add_on_s_user_or_unit_file_stops_the_install_before_any_change(
    script: str,
) -> None:
    loop = script[script.index('for record in ${OFF[@]+"${OFF[@]}"}; do') :]
    loop = loop[: loop.index("\ndone\n")]

    assert 'read -r addon name user <<<"$record"' in loop
    assert 'id "$user" >/dev/null 2>&1' in loop
    assert '[ -e "$SYSTEMD_DIR/$name" ]' in loop
    assert loop.count("fail ") == 2
    assert script.index('for record in ${OFF[@]+"${OFF[@]}"}; do') < script.index("sudo -n useradd")
    assert script.index('for record in ${OFF[@]+"${OFF[@]}"}; do') < script.index("systemctl")
    assert '"Turning it off"' in named_raw(script, "TEARDOWN")


def test_each_enabled_add_on_s_entry_point_checks_its_own_tables_before_any_unit(
    script: str,
) -> None:
    loop = script[script.index('CHECKED=" "') :]
    loop = loop[: loop.index("\ndone\n")]

    assert '"core "* | *" - "* | *" ${exec#*=} "*) continue ;;' in loop
    assert (
        'HOME_PLATFORM_PROFILE=production "$UV" run --project "$ROOT" --frozen "${exec#*=}"' in loop
    )
    assert '--config "$ROOT/config.toml" check-config || fail' in loop
    assert script.index('CHECKED=" "') < script.index("systemctl reenable")


def named_raw(script: str, variable: str) -> str:
    found = re.search(rf"^{variable}='([^']*)'$", script, re.MULTILINE)
    assert found is not None
    return found.group(1)


@pytest.mark.parametrize("unit", SERVICES, ids=unit_name)
def test_every_unit_is_confined_the_way_adr_0001_d10_says(unit: Path) -> None:
    lines = unit.read_text(encoding="utf-8").splitlines()

    for setting in CONFINEMENT:
        assert setting in lines, f"{unit.name}: {setting}"
    assert any(line.startswith("ReadWritePaths=") for line in lines), unit.name


@pytest.mark.parametrize("unit", SERVICES, ids=unit_name)
def test_every_unit_logs_to_the_journal_and_not_to_a_file(unit: Path) -> None:
    body = unit.read_text(encoding="utf-8")

    assert "append:" not in body, unit.name
    assert "LogRateLimitIntervalSec=0" in body.splitlines(), unit.name


def test_the_ui_the_sentinel_and_the_journal_units_are_the_only_units_that_read_the_journal(
    services: dict[str, str],
) -> None:
    readers = {
        name
        for name, body in services.items()
        for line in body.splitlines()
        if line.startswith("SupplementaryGroups=") and "systemd-journal" in line.split("=")[1]
    }

    assert readers == {UI_UNIT.name, SENTINEL_UNIT.name, ARCHIVE_UNIT.name, SNAPSHOT_UNIT.name}


def test_the_archive_works_on_the_way_down_and_never_on_a_restart(script: str) -> None:
    lines = ARCHIVE_UNIT.read_text(encoding="utf-8").splitlines()

    assert "Type=oneshot" in lines
    assert "RemainAfterExit=yes" in lines
    assert [line for line in lines if line.startswith("ExecStart=")] == [
        "ExecStart=-__ROOT__/.venv/bin/journal-archive boot"
    ]
    assert "ExecStop=__ROOT__/.venv/bin/journal-archive run" in lines
    assert "After=systemd-journald.service local-fs.target" in lines
    assert not any(line.startswith("PartOf=") for line in lines)
    assert "User=journal-archive" in lines
    assert kind_of(ARCHIVE_UNIT) == "start-once"
    assert "start-once" in selected(script, 'sudo -n systemctl start "$name"')
    assert "start-once" not in selected(script, 'sudo -n systemctl restart "$name"')
    assert 'systemctl restart "$ARCHIVE_UNIT"' not in script


def test_the_snapshot_runs_every_four_hours_and_stops_before_the_archive(script: str) -> None:
    unit = SNAPSHOT_UNIT.read_text(encoding="utf-8").splitlines()
    timer = SNAPSHOT_TIMER.read_text(encoding="utf-8").splitlines()

    assert "ExecStart=__ROOT__/.venv/bin/journal-archive snapshot" in unit
    assert "After=journal-archive.service systemd-journald.service local-fs.target" in unit
    assert "User=journal-archive" in unit
    assert {"OnBootSec=4h", "OnUnitActiveSec=4h"} <= set(timer)
    assert kind_of(SNAPSHOT_TIMER) == "start"
    assert kind_of(SNAPSHOT_UNIT) == "triggered"
    assert "start" in selected(script, 'sudo -n systemctl start "$name"')


@pytest.mark.parametrize("unit", (ARCHIVE_UNIT, SNAPSHOT_UNIT), ids=unit_name)
def test_the_archive_writes_only_the_directory_the_install_creates(unit: Path, script: str) -> None:
    writable = [
        line.removeprefix("ReadWritePaths=").split()
        for line in unit.read_text(encoding="utf-8").splitlines()
        if line.startswith("ReadWritePaths=")
    ]

    assert writable == [["__JOURNAL_DIR__"]]
    assert 'install -d -o "$ARCHIVE_USER" -g "$JOURNAL_GROUP" -m 2750 "$JOURNAL_DIR"' in script
    assert named(script, "JOURNAL_DIR") == "/var/lib/home-platform-journal"
    assert "s|__JOURNAL_DIR__|$JOURNAL_DIR|g" in script


def test_the_sleep_tick_writes_only_its_own_state_and_the_alarm_handed_to_it() -> None:
    lines = SLEEP_UNIT.read_text(encoding="utf-8").splitlines()
    writable = [
        line.removeprefix("ReadWritePaths=") for line in lines if line.startswith("ReadWritePaths=")
    ]
    handed = [line for line in lines if line.startswith("ExecStartPre=")]

    assert writable == ["/sys/class/rtc/rtc0/wakealarm"]
    assert "ProtectKernelTunables=yes" in lines
    assert handed == [
        "ExecStartPre=+/usr/bin/chgrp pi-sleep /sys/class/rtc/rtc0/wakealarm",
        "ExecStartPre=+/usr/bin/chmod 0664 /sys/class/rtc/rtc0/wakealarm",
    ]


def test_the_recorder_joins_the_sleep_tick_group_to_read_its_halt_intent() -> None:
    lines = ARCHIVE_UNIT.read_text(encoding="utf-8").splitlines()

    assert "SupplementaryGroups=systemd-journal pi-sleep" in lines


@pytest.mark.parametrize("unit", SERVICES, ids=unit_name)
def test_every_unit_runs_with_the_group_that_may_enter_the_checkout(unit: Path) -> None:
    lines = unit.read_text(encoding="utf-8").splitlines()
    user = next((line.removeprefix("User=") for line in lines if line.startswith("User=")), None)

    if user is None:
        assert "Group=home-platform" in lines, unit.name
    else:
        assert f"Group={user}" in lines, unit.name


def test_every_unit_user_joins_the_checkout_group(script: str) -> None:
    assert named(script, "CHECKOUT_GROUP") == "home-platform"
    assert '--groups "$CHECKOUT_GROUP" "$user"' in script
    assert 'usermod --append --groups "$CHECKOUT_GROUP" "$user"' in script
    assert script.index('sudo -n groupadd --system "$CHECKOUT_GROUP"') < script.index(
        "sudo -n useradd"
    )


@pytest.mark.parametrize("unit", [UNIT, UI_UNIT, NOTIFIER_UNIT], ids=unit_name)
def test_a_long_running_unit_is_ready_only_when_it_says_so(unit: Path) -> None:
    lines = unit.read_text(encoding="utf-8").splitlines()
    settings = dict(line.split("=", 1) for line in lines if "=" in line)

    assert settings["Type"] == "notify"
    assert "NotifyAccess" not in settings
    assert int(settings["TimeoutStartSec"]) > int(settings["RestartSec"])


def test_the_deploy_waits_on_readiness_and_not_on_a_moment_of_liveness(script: str) -> None:
    restarting = {row.name for row in listed() if row.kind.startswith("restart")}

    assert restarting == {path.name for path in LONG_RUNNING}
    assert selected(script, 'sudo -n systemctl restart "$name" || not_ready "$name"') == {
        "restart",
        "restart-last",
    }
    assert script.count('sudo -n systemctl restart "$name"') == 2
    assert not re.search(r"^\s*sleep \d", script, re.MULTILINE)


def settings_of(unit: Path) -> dict[str, str]:
    lines = unit.read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line)


@pytest.mark.parametrize("unit", LONG_RUNNING, ids=unit_name)
def test_a_long_running_unit_carries_a_watchdog_longer_than_its_start(unit: Path) -> None:
    settings = settings_of(unit)

    assert int(settings["WatchdogSec"]) > int(settings["TimeoutStartSec"])


@pytest.mark.parametrize("unit", LONG_RUNNING, ids=unit_name)
def test_a_restart_loop_ends_in_failed_rather_than_running_forever(unit: Path) -> None:
    settings = settings_of(unit)

    assert int(settings["StartLimitBurst"]) > 1
    assert int(settings["StartLimitIntervalSec"]) > int(settings["StartLimitBurst"]) * int(
        settings["RestartSec"]
    )


def test_the_sentinel_counts_the_restarts_of_exactly_the_units_that_restart() -> None:
    restarting = {unit.name for unit in SERVICES if settings_of(unit).get("Restart")}

    assert restarting == set(known().watched) == {unit.name for unit in LONG_RUNNING}


def test_the_broker_is_reloaded_only_when_the_acl_install_copied_something(script: str) -> None:
    installed = script.index('sudo -n install -C -v -o root -g "$BROKER_GROUP" -m 640')
    guard = script.index('if [ -n "$ACL_INSTALLED" ]; then')
    reload = script.index('sudo -n systemctl reload "$BROKER_UNIT"')

    assert installed < guard < reload
    assert script.count("sudo -n systemctl reload") == 1
    assert 'acl >"$STAGED_ACL" || fail' in script
    assert 'chmod 600 "$STAGED_ACL"' in script
    assert named(script, "BROKER_ACL") == "/etc/mosquitto/acl"


def test_the_broker_restarts_only_when_its_drop_in_or_log_changed_and_before_the_units(
    script: str,
) -> None:
    installed = script.index('sudo -n install -C -v -o root -g root -m 644 "$STAGED_DROPIN"')
    logged = script.index('sudo -n install -C -v -o root -g root -m 644 "$STAGED_LOG"')
    reloaded = script.index("sudo -n systemctl daemon-reload")
    guard = script.index('if [ -n "$DROPIN_INSTALLED$LOG_INSTALLED" ]; then')
    restart = script.index('sudo -n systemctl restart "$BROKER_UNIT"')
    units = script.index('sudo -n systemctl restart "$name"')

    assert installed < logged < reloaded < guard < restart < units
    assert script.count('systemctl restart "$BROKER_UNIT"') == 1
    assert 'install -m 600 "$ROOT/deploy/mosquitto/hardening.conf" "$STAGED_DROPIN"' in script
    assert named(script, "BROKER_DROPIN") == (
        "/etc/systemd/system/mosquitto.service.d/hardening.conf"
    )
    assert 'install -m 600 "$ROOT/deploy/mosquitto/log.conf" "$STAGED_LOG"' in script
    assert named(script, "BROKER_LOG") == "/etc/mosquitto/conf.d/log.conf"


def test_the_broker_logs_to_the_journal_with_its_own_priorities_and_no_timestamp() -> None:
    lines = BROKER_LOG.read_text(encoding="utf-8")

    assert lines.splitlines() == ["log_dest none", "log_dest syslog", "log_timestamp false"]


FRONTEND = DEPLOY.parents[1] / "frontend"
NODE_PIN = re.compile(r"^([0-9a-f]{64})  (node-v(\d+\.\d+\.\d+)-linux-arm64\.tar\.xz)\n\Z")
ASSIGNED = re.compile(r'^([A-Z_]+)="([^"]*)"$', re.MULTILINE)


def assigned(script: str, variable: str) -> str:
    values: dict[str, str] = dict(ASSIGNED.findall(script))
    return values[variable]


def test_the_node_pin_names_the_version_ci_builds_with() -> None:
    pinned = NODE_PIN.match((FRONTEND / ".node-sha256").read_text(encoding="utf-8"))

    assert pinned is not None
    assert pinned.group(3) == (FRONTEND / ".node-version").read_text(encoding="utf-8").strip()


def test_the_node_pin_and_the_served_build_are_paths_the_script_reads(script: str) -> None:
    assert assigned(script, "NODE_PIN") == "$ROOT/frontend/.node-sha256"
    assert assigned(script, "NODE_VERSION_FILE") == "$ROOT/frontend/.node-version"
    assert assigned(script, "SERVED_UI") == "$ROOT/frontend/build"
    assert "/build" in (FRONTEND / ".gitignore").read_text(encoding="utf-8").splitlines()


def test_node_comes_over_https_by_version_and_is_checked_before_it_is_unpacked(
    script: str,
) -> None:
    fetched = script.index('"$NODE_DIST/v$NODE_VERSION/$NODE_TARBALL"')
    checked = script.index('sha256sum --check --strict --quiet "$NODE_PIN"')
    unpacked = script.index('tar -xJf "$fetch/$NODE_TARBALL"')

    assert named(script, "NODE_DIST") == "https://nodejs.org/dist"
    assert "--proto '=https' --proto-redir '=https'" in script
    assert fetched < checked < unpacked
    assert "latest" not in script


def test_a_pin_that_disagrees_with_the_version_file_stops_the_install(script: str) -> None:
    assert '[ "$NODE_TARBALL" = "node-v$NODE_VERSION-$NODE_ARCH.tar.xz" ]' in script
    assert named(script, "NODE_ARCH") == "linux-arm64"


def test_the_toolchain_lives_in_the_operators_home_where_no_unit_reaches(script: str) -> None:
    toolchain = assigned(script, "TOOLCHAIN")

    assert toolchain.startswith("$HOME/")
    for variable in ("UI_WORK", "UI_BUILT_FROM", "NPM_CACHE"):
        assert assigned(script, variable).startswith("$TOOLCHAIN/"), variable
    assert "ProtectHome=yes" in UI_UNIT.read_text(encoding="utf-8").splitlines()
    assert 'as_user "$UI_USER" test -r "$UI_NEXT/index.html"' in script
    assert 'if as_user "$UI_USER" test -e "$TOOLCHAIN"; then' in script


def test_the_build_runs_no_install_script_and_builds_the_committed_tree(script: str) -> None:
    assert "npm ci --ignore-scripts" in script
    assert "npm run build" in script
    assert 'git -C "$ROOT" rev-parse --verify --quiet HEAD:frontend' in script
    assert 'git -C "$ROOT" archive --format=tar "$UI_TREE"' in script


def test_the_served_build_is_replaced_only_after_a_build_succeeds(script: str) -> None:
    built = script.index("&& npm run build")
    failed = script.index("the frontend build failed")
    swapped = script.index('mv "$SERVED_UI.new" "$SERVED_UI"')
    stamped = script.index('printf \'%s\\n\' "$UI_TREE" >"$UI_BUILT_FROM"')

    assert built < failed < swapped < stamped


def called(script: str, line: str) -> int:
    at = script.index(line)
    [*_, function] = re.findall(r"^(\w+)\(\) \{$", script[:at], flags=re.MULTILINE)
    return script.index(f"\n    {function}\n")


def test_the_new_build_is_swapped_in_only_as_platform_ui_restarts(script: str) -> None:
    restarted = [row.name for row in listed() if row.kind == "restart"]
    swapped = script.index(SWAP)

    assert script.index('"$UV" sync') < swapped
    assert selected(script, SWAP) == {"restart"}
    assert named(script, "UI_UNIT") == UI_UNIT.name
    assert UI_UNIT.name in restarted
    assert script.count("swap_frontend\n") == 1


def test_only_a_build_this_install_made_is_swapped_in(script: str) -> None:
    staged = re.findall(r'^\s*UI_NEXT="([^"]+)"$', script, flags=re.MULTILINE)

    assert staged == ["$SERVED_UI.new", "$SERVED_UI"]
    assert called(script, 'UI_NEXT="$SERVED_UI.new"') == script.index("\n    build_frontend\n")
    assert SWAP in script


def test_the_frontend_is_built_before_anything_is_synced_or_restarted(script: str) -> None:
    called = script.index("    build_frontend\n")

    assert called < script.index('"$UV" sync')
    assert called < script.index("systemctl daemon-reload")
    assert called < script.index(SWAP)


def test_each_add_on_with_a_unit_has_the_teardown_install_sh_names() -> None:
    teardown = named_raw(SCRIPT.read_text(encoding="utf-8"), "TEARDOWN")
    file, section = teardown.split(", ")
    for name, addon in installed().items():
        if not addon.units:
            continue
        text = (DEPLOY.parents[1] / file.replace("<name>", name)).read_text(encoding="utf-8")

        assert f"## {section.strip(chr(34))}" in text.splitlines(), name
