from __future__ import annotations

import fcntl
import hashlib
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from deployed import addon_deploy, unit_file
from home_platform.addons import DISTRIBUTION, distributions, installed, known
from home_platform.registry import CORE
from test_install_allowlist import allowlist, granted

REPO = Path(__file__).resolve().parents[1]
DEPLOY = REPO / "deploy"
SYSTEMD = "/etc/systemd/system"
PI_ROOT = "/srv/home_monitoring"
PI_HOME = "/home/michi"
TARGET = "home-monitoring.target"
ENACTOR = "pi-sleep.service"
RECORDER = "journal-archive.service"
BROKER = "mosquitto.service"
TREE = "0123456789abcdef0123456789abcdef01234567"
SCENARIOS = ("fresh", "steady")
ADDONS = tuple(installed())
ENABLED = ", ".join(f'"{name}"' for name in ADDONS)
RULED = tuple(
    name for name in ADDONS if (addon_deploy(name) / "polkit" / f"60-addon-{name}.rules").is_file()
)
PEOPLED = tuple(
    (name, unit.user) for name in ADDONS for unit in installed()[name].units if unit.user
)

STUBS = """
sudo() {
    if [ "${1-}" != -n ]; then
        echo "sudo without -n: $*" >&2
        return 99
    fi
    shift
    if [ "${1-}" = -u ]; then
        printf '%s\\n' "${*:2}" >>"$TRACE_DIR/probes"
        case "${3-} ${4-} ${5-}" in
            "test -e "*) return 1 ;;
            "test -r "*/config.toml)
                if [ "$SCENARIO" = steady ] || [ -e "$TRACE_DIR/repaired" ]; then
                    return 0
                fi
                return 1 ;;
        esac
        return 0
    fi
    printf '%s\\n' "$*" >>"$TRACE_DIR/root"
    case "$1 ${2-} ${3-}" in
        "chmod g+r "*) touch "$TRACE_DIR/repaired" ;;
        "install -C -v")
            if [ "$SCENARIO" = fresh ]; then
                printf "'%s' -> '%s'\\n" "${@: -2:1}" "${@: -1}"
            fi ;;
    esac
    return 0
}

id() {
    if [ "${1-}" = -nG ]; then
        if [ "$SCENARIO" = steady ]; then
            echo "$2"
        else
            echo "$2 home-platform"
        fi
        return 0
    fi
    if [ "$SCENARIO" = steady ]; then
        return 0
    fi
    return 1
}

getent() {
    case "$1 ${2-}" in
        "group home-platform")
            if [ "$SCENARIO" = steady ]; then
                return 0
            fi
            return 1 ;;
        passwd*) echo "michi:x:1000:1000::$PI_HOME:/bin/bash" ;;
    esac
    return 0
}

stat() {
    echo michi
}

readlink() {
    echo /opt/uv/python/cpython-3.12/bin/python3.12
}

git() {
    echo __TREE__
}

systemctl() {
    return 0
}

uv() {
    if [ "$1" = sync ]; then
        printf '%s\\n' "$*" >>"$TRACE_DIR/uv"
    fi
    case " $* " in
        *" install-plan "* | *" acl "*)
            while [ "$1" != python ]; do
                shift
            done
            shift
            "$PYTHON" "$@"
            return ;;
    esac
    return 0
}
""".replace("__TREE__", TREE)
STUBBED = ("sudo", "id", "getent", "stat", "readlink", "git", "systemctl", "uv")
GUARD = """#!/bin/sh
echo "$0 ran as a process, not as the function BASH_ENV defines" >&2
exit 97
"""


@dataclass(frozen=True, slots=True)
class Trace:
    scenario: str
    root: list[list[str]]
    probes: list[list[str]]
    syncs: list[list[str]]
    output: str
    returncode: int


TRACES = TypeAdapter(Trace)


def lay_out(base: Path, enabled: str) -> tuple[Path, Path, Path]:
    checkout = base / "srv"
    home = base / "home"
    stubs = base / "bin"
    shutil.copytree(DEPLOY / "systemd", checkout / "deploy" / "systemd")
    shutil.copytree(DEPLOY / "polkit", checkout / "deploy" / "polkit")
    shutil.copytree(DEPLOY / "mosquitto", checkout / "deploy" / "mosquitto")
    for name in ADDONS:
        if addon_deploy(name).is_dir():
            shutil.copytree(addon_deploy(name), checkout / "addons" / name / "deploy")
    (checkout / "frontend" / "build").mkdir(parents=True)
    (checkout / "frontend" / "build" / "index.html").write_text("", encoding="utf-8")
    for pin in (".node-version", ".node-sha256"):
        shutil.copy(REPO / "frontend" / pin, checkout / "frontend" / pin)
    (checkout / "config.toml").write_text(f"[addons]\nenabled = [{enabled}]\n", encoding="utf-8")
    toolchain = home / ".local" / "share" / "home-platform-ui"
    toolchain.mkdir(parents=True)
    (toolchain / "built-from").write_text(f"{TREE}\n", encoding="utf-8")
    stubs.mkdir()
    (stubs / "stubs.bash").write_text(STUBS, encoding="utf-8")
    for name in STUBBED:
        (stubs / name).write_text(GUARD, encoding="utf-8")
        (stubs / name).chmod(0o755)
    return checkout, home, stubs


def normalised(line: str, checkout: Path, home: Path) -> list[str]:
    line = line.replace(str(checkout), PI_ROOT).replace(str(home), PI_HOME)
    return line.split()


def run(base: Path, scenario: str, enabled: str = ENABLED) -> Trace:
    checkout, home, stubs = lay_out(base, enabled)
    bash = shutil.which("bash")
    assert bash is not None
    assert " " not in str(base)
    environment = {
        "PATH": f"{stubs}:/usr/bin:/bin",
        "BASH_ENV": str(stubs / "stubs.bash"),
        "HOME": str(home),
        "SCENARIO": scenario,
        "TRACE_DIR": str(base),
        "PI_HOME": PI_HOME,
        "PYTHON": sys.executable,
    }
    done = subprocess.run(
        [bash, str(checkout / "deploy" / "systemd" / "install.sh")],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    def read(name: str) -> list[list[str]]:
        path = base / name
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        return [normalised(line, checkout, home) for line in lines]

    return Trace(
        scenario,
        read("root"),
        read("probes"),
        read("uv"),
        done.stdout + done.stderr,
        done.returncode,
    )


def traced(factory: pytest.TempPathFactory, scenario: str, enabled: str = ENABLED) -> Trace:
    key = f"{scenario}-{hashlib.sha256(enabled.encode()).hexdigest()[:12]}"
    if "PYTEST_XDIST_WORKER" not in os.environ:
        return run(factory.mktemp(key), scenario, enabled)
    shared = factory.getbasetemp().parent
    stored = shared / f"{key}.json"
    with (shared / f"{key}.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if stored.exists():
            return TRACES.validate_json(stored.read_bytes())
        done = run(factory.mktemp(key), scenario, enabled)
        stored.write_bytes(TRACES.dump_json(done))
        return done


@pytest.fixture(scope="module", params=SCENARIOS)
def trace(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> Trace:
    done = traced(tmp_path_factory, str(request.param))
    assert done.returncode == 0, done.output
    return done


def systemctl(trace: Trace, verb: str) -> list[str]:
    return [command[2] for command in trace.root if command[:2] == ["systemctl", verb]]


def test_every_root_command_the_script_runs_is_an_allowlist_entry_word_for_word(
    trace: Trace,
) -> None:
    allowed = granted(allowlist(), "root")

    assert trace.root
    for command in trace.root:
        assert [Path(command[0]).name, *command[1:]] in allowed, " ".join(command)


def test_every_probe_is_true_or_test_as_a_unit_user_the_allowlist_names(trace: Trace) -> None:
    assert trace.probes
    for user, verb, *_ in trace.probes:
        assert [verb] in granted(allowlist(), user), f"{verb} as {user}"


def test_every_shipped_unit_and_the_target_is_installed(trace: Trace) -> None:
    installed = {
        Path(command[-1]).name
        for command in trace.root
        if command[:6] == ["install", "-o", "root", "-g", "root", "-m"]
        and command[-1].startswith(f"{SYSTEMD}/")
    }
    shipped = {unit.name for unit in known().units if unit.shipped}

    assert installed == shipped | {TARGET}


def test_every_unit_user_is_probed(trace: Trace) -> None:
    users = {unit.user for unit in known().units if unit.user}

    assert {user for user, *_ in trace.probes} == users


def test_what_is_enabled_is_what_carries_an_install_section(trace: Trace) -> None:
    sections = {
        unit.name
        for unit in known().units
        if unit.shipped and "[Install]" in unit_file(unit.name).read_text(encoding="utf-8")
    }

    assert set(systemctl(trace, "reenable")) == sections | {TARGET}
    assert systemctl(trace, "reenable")[0] == TARGET
    assert not systemctl(trace, "enable")


def test_every_enabled_unit_is_started_or_restarted_once(trace: Trace) -> None:
    run = systemctl(trace, "start") + [
        name for name in systemctl(trace, "restart") if name != BROKER
    ]

    assert sorted(run) == sorted(systemctl(trace, "reenable"))


def test_the_target_starts_before_any_unit_restarts(trace: Trace) -> None:
    lines = [" ".join(command) for command in trace.root]
    started = lines.index(f"systemctl start {TARGET}")

    assert all(
        lines.index(line) > started
        for line in lines
        if line.startswith("systemctl restart ") and not line.endswith(BROKER)
    )


def test_the_enactor_restarts_after_every_other_unit(trace: Trace) -> None:
    started = [
        command[2]
        for command in trace.root
        if command[:2] in (["systemctl", "start"], ["systemctl", "restart"])
    ]

    assert started[-1] == ENACTOR
    assert started.count(ENACTOR) == 1


def test_the_recorder_is_started_and_never_restarted(trace: Trace) -> None:
    assert RECORDER in systemctl(trace, "start")
    assert RECORDER not in systemctl(trace, "restart")


def test_the_broker_restarts_before_any_unit_only_when_its_files_changed(trace: Trace) -> None:
    restarted = systemctl(trace, "restart")
    changed = trace.scenario == "fresh"

    assert (BROKER in restarted) is changed
    assert (BROKER in systemctl(trace, "reload")) is changed
    if changed:
        assert restarted[0] == BROKER


def test_it_ends_by_naming_every_enabled_unit_as_running(trace: Trace) -> None:
    final = trace.output.splitlines()[-1]

    assert final.endswith("running")
    for name in systemctl(trace, "reenable"):
        assert name in final, name


def installed_units(trace: Trace) -> set[str]:
    return {
        Path(command[-1]).name
        for command in trace.root
        if command[:6] == ["install", "-o", "root", "-g", "root", "-m"]
        and command[-1].startswith(f"{SYSTEMD}/")
    }


def test_a_core_install_on_a_pi_that_never_saw_an_add_on_installs_core_alone(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    done = traced(tmp_path_factory, "fresh", enabled="")

    assert done.returncode == 0, done.output
    assert installed_units(done) == {unit.name for unit in CORE.units if unit.shipped} | {TARGET}
    for name in ADDONS:
        assert not any(name in " ".join(command) for command in done.root)
        assert not any(name in " ".join(probe) for probe in done.probes)


@pytest.mark.parametrize("addon", RULED)
def test_an_enabled_add_on_s_polkit_rule_is_installed_from_its_folder(
    trace: Trace, addon: str
) -> None:
    rule = f"/etc/polkit-1/rules.d/60-addon-{addon}.rules"

    assert any(command[0] == "install" and command[-1] == rule for command in trace.root)


@pytest.mark.parametrize(("addon", "user"), PEOPLED)
def test_a_turned_off_add_on_whose_user_remains_stops_the_install_before_any_unit(
    tmp_path_factory: pytest.TempPathFactory, addon: str, user: str
) -> None:
    done = traced(tmp_path_factory, "steady", enabled="")

    assert done.returncode == 1
    assert f"the add-on {addon} is turned off, and its user {user} still exists" in done.output
    assert f"addons/{addon}/MANUAL_STEPS.md" in done.output
    assert not any(command[0] in ("systemctl", "useradd", "usermod") for command in done.root)
    assert not any(command[-1].startswith(f"{SYSTEMD}/") for command in done.root)


def test_the_environment_is_synced_with_core_and_each_enabled_add_on_s_package(
    trace: Trace,
) -> None:
    packages = dict.fromkeys((DISTRIBUTION, *(distributions()[name] for name in ADDONS)))

    assert trace.syncs == [
        [
            "sync",
            "--project",
            PI_ROOT,
            "--frozen",
            *(part for name in packages for part in ("--package", name)),
        ]
    ]
