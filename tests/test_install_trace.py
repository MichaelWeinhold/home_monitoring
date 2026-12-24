from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from home_platform.addons import known
from test_install_allowlist import allowlist, granted

REPO = Path(__file__).resolve().parents[1]
DEPLOY = REPO / "deploy"
SUDOERS = DEPLOY / "sudoers" / "020_briefing-deploy"
SYSTEMD = "/etc/systemd/system"
PI_ROOT = "/srv/home_monitoring"
PI_HOME = "/home/michi"
TARGET = "home-monitoring.target"
ENACTOR = "pi-sleep.service"
RECORDER = "journal-archive.service"
BROKER = "mosquitto.service"
TREE = "0123456789abcdef0123456789abcdef01234567"
SCENARIOS = ("fresh", "steady")

SUDO = """#!/bin/bash
[ "$1" = "-n" ] || { echo "sudo without -n: $*" >&2; exit 99; }
shift
if [ "$1" = "-u" ]; then
    printf '%s\\n' "${*:2}" >>"$TRACE_DIR/probes"
    case "$3 $4 $5" in
        "test -e "*) exit 1 ;;
        "test -r "*/config.toml) [ "$SCENARIO" = steady ] || [ -e "$TRACE_DIR/repaired" ] ;;
        *) exit 0 ;;
    esac
    exit
fi
printf '%s\\n' "$*" >>"$TRACE_DIR/root"
case "$1 $2 $3" in
    "chmod g+r "*) touch "$TRACE_DIR/repaired" ;;
    "install -C -v") [ "$SCENARIO" = fresh ] && printf "'%s' -> '%s'\\n" "${@: -2:1}" "${@: -1}" ;;
esac
exit 0
"""

STUBS = {
    "sudo": SUDO,
    "id": """#!/bin/bash
if [ "$1" = "-nG" ]; then
    [ "$SCENARIO" = steady ] && echo "$2" || echo "$2 home-platform"
    exit 0
fi
[ "$SCENARIO" = steady ]
""",
    "getent": """#!/bin/bash
case "$1 $2" in
    "group home-platform") [ "$SCENARIO" = steady ] ;;
    "group "*) exit 0 ;;
    passwd*) echo "michi:x:1000:1000::$PI_HOME:/bin/bash" ;;
esac
""",
    "stat": "#!/bin/bash\necho michi\n",
    "readlink": "#!/bin/bash\necho /opt/uv/python/cpython-3.12/bin/python3.12\n",
    "git": f"#!/bin/bash\necho {TREE}\n",
    "systemctl": "#!/bin/bash\nexit 0\n",
    "uv": """#!/bin/bash
case " $* " in
    *" briefing-agent "*) echo "state  /var/lib/briefing-agent/state.db (schema 3)" ;;
esac
exit 0
""",
}


@dataclass(frozen=True, slots=True)
class Trace:
    scenario: str
    root: list[list[str]]
    probes: list[list[str]]
    output: str


def lay_out(base: Path) -> tuple[Path, Path, Path]:
    checkout = base / "srv"
    home = base / "home"
    stubs = base / "bin"
    shutil.copytree(DEPLOY / "systemd", checkout / "deploy" / "systemd")
    shutil.copytree(DEPLOY / "polkit", checkout / "deploy" / "polkit")
    shutil.copytree(DEPLOY / "mosquitto", checkout / "deploy" / "mosquitto")
    (checkout / "frontend" / "build").mkdir(parents=True)
    (checkout / "frontend" / "build" / "index.html").write_text("", encoding="utf-8")
    for pin in (".node-version", ".node-sha256"):
        shutil.copy(REPO / "frontend" / pin, checkout / "frontend" / pin)
    (checkout / "config.toml").write_text("", encoding="utf-8")
    toolchain = home / ".local" / "share" / "home-platform-ui"
    toolchain.mkdir(parents=True)
    (toolchain / "built-from").write_text(f"{TREE}\n", encoding="utf-8")
    stubs.mkdir()
    for name, body in STUBS.items():
        (stubs / name).write_text(body, encoding="utf-8")
        (stubs / name).chmod(0o755)
    return checkout, home, stubs


def normalised(line: str, checkout: Path, home: Path) -> list[str]:
    line = line.replace(str(checkout), PI_ROOT).replace(str(home), PI_HOME)
    return line.split()


def run(base: Path, scenario: str) -> Trace:
    checkout, home, stubs = lay_out(base)
    bash = shutil.which("bash")
    assert bash is not None
    assert " " not in str(base)
    environment = {
        "PATH": f"{stubs}:/usr/bin:/bin",
        "HOME": str(home),
        "SCENARIO": scenario,
        "TRACE_DIR": str(base),
        "PI_HOME": PI_HOME,
    }
    done = subprocess.run(
        [bash, str(checkout / "deploy" / "systemd" / "install.sh")],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr

    def read(name: str) -> list[list[str]]:
        path = base / name
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        return [normalised(line, checkout, home) for line in lines]

    return Trace(scenario, read("root"), read("probes"), done.stdout)


@pytest.fixture(scope="module", params=SCENARIOS)
def trace(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> Trace:
    scenario = str(request.param)
    return run(tmp_path_factory.mktemp(scenario), scenario)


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
        if unit.shipped
        and "[Install]" in (DEPLOY / "systemd" / unit.name).read_text(encoding="utf-8")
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
