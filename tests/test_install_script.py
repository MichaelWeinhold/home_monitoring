from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parents[1] / "deploy" / "systemd"
SCRIPT = DEPLOY / "install.sh"
UNIT = DEPLOY / "briefing-agent.service"
PLACEHOLDER = re.compile(r"__[A-Z]+__")
STAGED = re.compile(r'^sed .*>"(\$\w+)"$', re.MULTILINE)


@pytest.fixture(scope="module")
def script() -> str:
    return SCRIPT.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def unit() -> str:
    return UNIT.read_text(encoding="utf-8")


def test_the_script_parses() -> None:
    bash = shutil.which("bash")
    assert bash is not None
    assert subprocess.run([bash, "-n", str(SCRIPT)], check=False).returncode == 0


def test_every_placeholder_in_the_unit_is_substituted(script: str, unit: str) -> None:
    for placeholder in sorted(set(PLACEHOLDER.findall(unit))):
        assert f"s|{placeholder}|" in script


def test_the_placeholder_guard_reads_the_file_sed_writes(script: str) -> None:
    written = STAGED.search(script)
    assert written is not None
    staged = written.group(1)

    assert f"grep -qE '__[A-Z]+__' \"{staged}\"" in script
    assert f'rm -f "{staged}"' in script


def test_nothing_is_staged_in_tmp(script: str) -> None:
    assert "/tmp" not in script


def test_the_entry_point_it_demands_is_the_one_the_unit_starts(script: str, unit: str) -> None:
    demanded = re.search(r'grep -q "\^(ExecStart=\S+) "', script)
    assert demanded is not None
    assert f"{demanded.group(1)} " in unit


def test_the_profile_line_it_demands_is_the_one_the_unit_sets(script: str, unit: str) -> None:
    demanded = re.search(r'grep -qx "(Environment=\S+)"', script)
    assert demanded is not None
    assert demanded.group(1) in unit.splitlines()


def test_nothing_outside_the_checkout_is_chmodded_or_chowned(script: str) -> None:
    for command in re.findall(r"sudo -n (?:chmod|chown|chgrp) \S+ (\S+)", script):
        assert command.startswith(('"$ROOT', '"$STATE_DIR', '"$LOG_DIR')), command


def test_a_login_home_is_refused_before_any_mode_is_changed(script: str) -> None:
    assert script.index('is_login_home "$ROOT"') < script.index('sudo -n chmod 750 "$ROOT"')
    assert "will not widen one" in script


def test_the_checkout_group_and_mode_are_set_before_they_are_tested(script: str) -> None:
    assert script.index('sudo -n chmod 750 "$ROOT"') < script.index(
        'if ! as_service test -x "$ROOT"'
    )
    assert script.index('sudo -n chgrp "$SERVICE_USER" "$ROOT"') < script.index(
        'if ! as_service test -x "$ROOT"'
    )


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
    assert sync < script.rindex('as_service test -x "$INTERPRETER"')


def test_a_managed_interpreter_is_installed_outside_any_home(script: str) -> None:
    directory = re.search(r'^PYTHON_DIR="([^"]+)"', script, re.MULTILINE)
    assert directory is not None
    assert not directory.group(1).startswith("/home")
    assert 'export UV_PYTHON_INSTALL_DIR="$PYTHON_DIR"' in script
    assert script.index("export UV_PYTHON_INSTALL_DIR") < script.index('"$UV" sync')


def test_only_the_environment_inside_the_checkout_is_removed(script: str) -> None:
    assert re.findall(r"rm -rf (\S+)", script) == ['"$ROOT/.venv"']


def test_the_env_file_is_set_to_a_mode_no_wider_than_640(script: str) -> None:
    modes = re.findall(r'sudo -n chmod (\d+) "\$ROOT/\.env"', script)
    assert modes == ["640"]


def test_the_broker_credential_is_checked_under_the_production_profile(script: str) -> None:
    checked = re.search(
        r"HOME_PLATFORM_PROFILE=production [^\n]*python -m home_platform\.bus", script
    )
    assert checked is not None
    assert '--env-file "$ROOT/.env" check-config' in script


def test_the_configuration_is_checked_before_any_unit_is_installed(script: str) -> None:
    assert script.index("python -m home_platform.bus") < script.index("systemctl enable")
