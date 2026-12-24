from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Final

from home_platform.addons import installed, known
from home_platform.profile import PRODUCTION_STATE
from home_platform.registry import CHECKOUT, Unit

HOST_ENV: Final = "HOME_MONITORING_PI_HOST"
ROOT_ENV: Final = "HOME_MONITORING_PI_ROOT"
SSH: Final = "ssh"
CONNECT_TIMEOUT: Final = 5
COMMAND_TIMEOUT: Final = 30.0
TIMED_OUT: Final = 124
UNAVAILABLE: Final = 127
SSH_OPTIONS: Final = (
    "-o",
    "BatchMode=yes",
    "-o",
    f"ConnectTimeout={CONNECT_TIMEOUT}",
    "-o",
    "StrictHostKeyChecking=yes",
)
BRANCH: Final = "production"
OPERATOR: Final = "operator"
SERVICE: Final = "units"
SYSTEM: Final = "system"
DEPLOYED_FILES: Final = ("config.toml",)
VENV_PYTHON: Final = ".venv/bin/python"
REPOSITORY: Final = Path(__file__).resolve().parents[1]
ROOT_PLACEHOLDER: Final = "__ROOT__"
EXEC_START: Final = re.compile(r"^ExecStart=[-+!@:]*(\S+)", re.MULTILINE)
USER: Final = re.compile(r"^User=(\S+)", re.MULTILINE)
STEPS: Final = "docs/manual-steps"
LAPTOP_SECTION: Final = "Reaching the Pi from a laptop"
PI_SECTION: Final = "Raspberry Pi host"
SUDO_SECTION: Final = "SSH and sudo on the Pi"
SPLIT_SECTION: Final = "One user and one state directory per unit"
FIREWALL_SECTION: Final = "The host firewall"
HARDENING_SECTION: Final = "3. `PasswordAuthentication no`, and `PermitRootLogin no`"
UPDATES_SECTION: Final = "Security updates"
FILES: Final = {
    LAPTOP_SECTION: "reaching-the-pi-from-a-laptop.md",
    PI_SECTION: "raspberry-pi-host.md",
    SUDO_SECTION: "ssh-and-sudo.md",
    SPLIT_SECTION: "unit-users.md",
    FIREWALL_SECTION: "host-firewall.md",
    HARDENING_SECTION: "ssh-and-sudo.md",
    UPDATES_SECTION: "security-updates.md",
}


@dataclass(frozen=True, slots=True)
class Result:
    code: int
    out: str
    err: str


@dataclass(frozen=True, slots=True)
class HostFile:
    installed: str
    tracked: str
    section: str


HOST_FILES: Final = (
    HostFile("/etc/nftables.conf", "deploy/nftables/nftables.conf", FIREWALL_SECTION),
    HostFile(
        "/etc/systemd/system/nftables.service.d/10-home-monitoring.conf",
        "deploy/nftables/10-home-monitoring.conf",
        FIREWALL_SECTION,
    ),
    HostFile(
        "/etc/ssh/sshd_config.d/10-hardening.conf",
        "deploy/ssh/10-hardening.conf",
        HARDENING_SECTION,
    ),
    HostFile(
        "/etc/apt/apt.conf.d/52home-monitoring", "deploy/apt/52home-monitoring", UPDATES_SECTION
    ),
)
SHORT_HASH: Final = 8


Runner = Callable[[Sequence[str]], Result]
Resolver = Callable[[str], str]


def cite(section: str) -> str:
    return f'{STEPS}/{FILES[section]}, "{section}"'


class PreflightError(RuntimeError):
    def __init__(self, reason: str, section: str) -> None:
        super().__init__(reason)
        self.section = section


@dataclass(frozen=True, slots=True)
class Remote:
    host: str
    root: PurePosixPath
    run: Runner
    resolve: Resolver

    def locally(self, *arguments: str) -> Result:
        return self.run([SSH, *arguments])

    def remotely(self, script: str) -> Result:
        return self.run([SSH, *SSH_OPTIONS, self.host, script])

    @property
    def quoted_root(self) -> str:
        return shlex.quote(str(self.root))


@dataclass(frozen=True, slots=True)
class Check:
    marker: str
    principal: str
    run: Callable[[Remote], str]


def run_command(argv: Sequence[str]) -> Result:
    try:
        completed = subprocess.run(
            list(argv),
            capture_output=True,
            text=True,
            timeout=COMMAND_TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return Result(TIMED_OUT, "", f"no answer within {COMMAND_TIMEOUT:.0f}s")
    except OSError as error:
        return Result(UNAVAILABLE, "", str(error))
    return Result(completed.returncode, completed.stdout, completed.stderr)


def address_of(hostname: str) -> str:
    try:
        found = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
    except OSError:
        raise PreflightError(
            f"{hostname} does not resolve from this machine — an mDNS name such as "
            "rasperypi5.local resolves on the home network and nowhere else",
            LAPTOP_SECTION,
        ) from None
    return sorted({str(info[4][0]) for info in found})[0]


def detail(result: Result) -> str:
    text = result.err.strip() or result.out.strip()
    return text.splitlines()[0] if text else f"exit status {result.code}"


def reported(output: str) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for line in output.splitlines():
        key, _, value = line.strip().partition(" ")
        if key:
            pairs.append((key, value.strip()))
    return pairs


def settings_of(output: str) -> dict[str, str]:
    settings: dict[str, str] = {}
    for key, value in reported(output):
        settings.setdefault(key.lower(), value)
    return settings


def marked(result: Result, marker: str) -> list[str]:
    return [value for key, value in reported(result.out) if key == marker]


def unit_directories() -> tuple[Path, ...]:
    return (
        REPOSITORY / "deploy" / "systemd",
        *(REPOSITORY / "addons" / name / "deploy" / "systemd" for name in sorted(installed())),
    )


def unit_files(pattern: str) -> list[Path]:
    return sorted(
        (unit for directory in unit_directories() for unit in directory.glob(pattern)),
        key=lambda unit: unit.name,
    )


def platform_units() -> list[str]:
    return sorted(unit.name for unit in (*unit_files("*.service"), *unit_files("*.timer")))


def entry_points(root: PurePosixPath) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for unit in unit_files("*.service"):
        body = unit.read_text(encoding="utf-8")
        user = USER.search(body)
        if user is None:
            continue
        started = EXEC_START.search(body)
        if started is None:
            raise PreflightError(f"{unit.name} in this repository names no ExecStart", PI_SECTION)
        pair = (user.group(1), started.group(1).replace(ROOT_PLACEHOLDER, str(root)))
        if pair not in found:
            found.append(pair)
    return found


def refused_sudo(user: str) -> str:
    return (
        f"whether {user} may read what its unit reads is a question only the kernel answers, "
        f"and asking it needs sudo -n -u {user} on the Pi. sudo refused without a password, "
        "so the answer is unknown rather than good — the allowlist has to let the operator "
        f"run true and test as {user}"
    )


def check_ssh(remote: Remote) -> str:
    binary = shutil.which(SSH)
    if binary is None:
        raise PreflightError("ssh is not on PATH", LAPTOP_SECTION)
    result = remote.locally("-G", remote.host)
    if result.code != 0:
        raise PreflightError(f"ssh -G {remote.host} failed: {detail(result)}", LAPTOP_SECTION)
    settings = settings_of(result.out)
    hostname = settings.get("hostname", "")
    user = settings.get("user", "")
    identity = settings.get("identityfile", "no key")
    if not hostname or not user:
        raise PreflightError(
            f"ssh -G {remote.host} named no hostname or no user, so the alias is unknown",
            LAPTOP_SECTION,
        )
    return (
        f"{binary} resolves {remote.host} to {user}@{hostname} "
        f"at {remote.resolve(hostname)}, key {identity}"
    )


def check_connection(remote: Remote) -> str:
    result = remote.remotely("true")
    if result.code != 0:
        raise PreflightError(
            f"{remote.host} refused a non-interactive connection: {detail(result)}",
            LAPTOP_SECTION,
        )
    return (
        f"connected to {remote.host} with BatchMode=yes, StrictHostKeyChecking=yes "
        f"and ConnectTimeout={CONNECT_TIMEOUT}"
    )


UV_SCRIPT: Final = """
for candidate in "$(command -v uv 2>/dev/null)" "$HOME/.local/bin/uv" /usr/local/bin/uv; do
    [ -x "$candidate" ] || continue
    echo "$candidate"
    "$candidate" --version
    exit 0
done
exit 1
"""


def check_uv(remote: Remote) -> str:
    result = remote.remotely(UV_SCRIPT)
    lines = [line.strip() for line in result.out.splitlines()]
    path = lines[0] if lines else ""
    version = lines[1] if len(lines) > 1 else ""
    if result.code != 0 or not path or not version:
        raise PreflightError(
            f"uv is on no known path on {remote.host} — a non-interactive ssh command gets a "
            "minimal PATH that holds neither ~/.local/bin nor an interactive shell's profile",
            PI_SECTION,
        )
    return (
        f"{version} at {path} — run install.sh with PATH={PurePosixPath(path).parent}:$PATH, "
        "and nothing at runtime needs it"
    )


CHECKOUT_SCRIPT: Final = """
root={root}
if [ ! -d "$root" ]; then echo absent; exit 0; fi
if [ ! -d "$root/.git" ]; then echo untracked; exit 0; fi
echo "branch $(git -C "$root" rev-parse --abbrev-ref HEAD)"
echo "head $(git -C "$root" rev-parse --short HEAD)"
echo "dirty $(git -C "$root" status --porcelain | wc -l)"
"""


def check_checkout(remote: Remote) -> str:
    result = remote.remotely(CHECKOUT_SCRIPT.format(root=remote.quoted_root))
    if result.code != 0:
        raise PreflightError(
            f"{remote.root} could not be read on {remote.host}: {detail(result)}", PI_SECTION
        )
    facts = dict(reported(result.out))
    if "absent" in facts:
        raise PreflightError(
            f"{remote.root} does not exist on {remote.host} — install.sh has never run there",
            PI_SECTION,
        )
    if "untracked" in facts:
        raise PreflightError(f"{remote.root} on {remote.host} is not a git checkout", PI_SECTION)
    branch = facts.get("branch", "")
    if branch != BRANCH:
        raise PreflightError(
            f"{remote.root} is on {branch or 'no branch'} rather than {BRANCH}", PI_SECTION
        )
    if facts.get("dirty") != "0":
        raise PreflightError(
            f"{remote.root} has {facts.get('dirty', 'unknown')} uncommitted changes — "
            "git pull fails halfway in this state",
            PI_SECTION,
        )
    return f"{remote.root} is a clean {BRANCH} checkout at {facts.get('head', 'unknown')}"


ACCOUNT_SCRIPT: Final = """
for user in {users}; do
    if ! id "$user" >/dev/null 2>&1; then echo "absent user $user"; exit 0; fi
    if ! sudo -n -u "$user" true 2>/dev/null; then echo "unaskable $user"; exit 0; fi
done
for owned in {owned}; do
    user=${{owned%%:*}}
    directory=${{owned#*:}}
    if [ ! -d "$directory" ]; then
        echo "absent $directory"
    elif sudo -n -u "$user" test -w "$directory"; then
        echo "writable $directory"
    else
        echo "unwritable $user $directory"
    fi
done
for barred in {barred}; do
    user=${{barred%%:*}}
    directory=${{barred#*:}}
    if sudo -n -u "$user" test -x "$directory"; then echo "exposed $user $directory"; fi
done
"""


def accounts() -> list[str]:
    return sorted({unit.user for unit in known().units if unit.user})


def directory_of(unit: Unit) -> str:
    return (PRODUCTION_STATE / unit.directory).as_posix()


def owned() -> list[tuple[str, str]]:
    return [(unit.user, directory_of(unit)) for unit in known().units if unit.state and unit.user]


def scheduled() -> frozenset[str]:
    return frozenset(
        directory_of(unit)
        for unit in known().units
        if unit.state and unit.user and f"{unit.directory}.timer" in known().by_name
    )


def barred() -> list[tuple[str, str]]:
    joined = {unit.user: unit.groups for unit in known().units if unit.user}
    return [
        (user, directory)
        for owner, directory in owned()
        for user, groups in sorted(joined.items())
        if user != owner and owner not in groups
    ]


def pairs(found: Sequence[tuple[str, str]]) -> str:
    return " ".join(shlex.quote(f"{user}:{path}") for user, path in found)


def check_account(remote: Remote) -> str:
    result = remote.remotely(
        ACCOUNT_SCRIPT.format(
            users=" ".join(shlex.quote(user) for user in accounts()),
            owned=pairs(owned()),
            barred=pairs(barred()),
        )
    )
    if result.code != 0:
        raise PreflightError(f"{remote.host} could not be read: {detail(result)}", PI_SECTION)
    unaskable = marked(result, "unaskable")
    if unaskable:
        raise PreflightError(refused_sudo(unaskable[0]), SUDO_SECTION)
    absent = marked(result, "absent")
    unmade = [directory for directory in absent if directory in scheduled()]
    missing = [directory for directory in absent if directory not in scheduled()]
    if missing:
        raise PreflightError(
            f"{remote.host} has no {', '.join(missing)} — a unit's state directory is made by "
            "systemd the first time the unit starts, and the state the agent's directory used "
            "to hold for every unit is moved there once by hand",
            SPLIT_SECTION,
        )
    unwritable = marked(result, "unwritable")
    if unwritable:
        raise PreflightError(
            f"{'; '.join(unwritable)}: that user cannot write its own state directory — "
            "StateDirectory= makes it owned by the unit's user, so whatever made it did it "
            "another way",
            SPLIT_SECTION,
        )
    exposed = marked(result, "exposed")
    if exposed:
        raise PreflightError(
            f"{'; '.join(exposed)}: a unit user can enter another unit's state directory that "
            "is not shared with it — StateDirectoryMode=0750 and one group per unit are what "
            "keep them apart",
            SPLIT_SECTION,
        )
    made = (
        f"{len(accounts())} unit users exist, each can write its own state directory under "
        f"{PRODUCTION_STATE.as_posix()}, and none can enter one not shared with it"
    )
    if not unmade:
        return made
    return f"{made}; {', '.join(unmade)} is made by its timer's first run"


DEPLOYMENT_SCRIPT: Final = """
for user in {users}; do
    if ! sudo -n -u "$user" true 2>/dev/null; then echo "unaskable $user"; exit 0; fi
    if ! sudo -n -u "$user" test -x {root}; then echo "unreachable $user"; exit 0; fi
done
for path in {readable}; do
    if [ ! -e "$path" ]; then echo "absent $path"; fi
done
for path in {readable}; do
    for user in {users}; do
        if [ -e "$path" ] && ! sudo -n -u "$user" test -r "$path"; then
            echo "unreadable $user $path"
        fi
    done
done
interpreter=$(readlink -f {interpreter} 2>/dev/null || true)
if [ -z "$interpreter" ]; then echo "absent {interpreter}"; else echo "interpreter $interpreter"; fi
for started in {executable}; do
    user=${{started%%:*}}
    path=${{started#*:}}
    if [ ! -e "$path" ]; then
        echo "absent $path"
    elif ! sudo -n -u "$user" test -x "$path"; then
        echo "inexecutable $user $path"
    elif [ -n "$interpreter" ] && ! sudo -n -u "$user" test -x "$interpreter"; then
        echo "unreachable-interpreter $user $interpreter"
    fi
done
"""


def check_deployment(remote: Remote) -> str:
    started = entry_points(remote.root)
    result = remote.remotely(
        DEPLOYMENT_SCRIPT.format(
            users=" ".join(shlex.quote(user) for user in accounts()),
            root=remote.quoted_root,
            readable=" ".join(shlex.quote(str(remote.root / name)) for name in DEPLOYED_FILES),
            executable=pairs(started),
            interpreter=shlex.quote(str(remote.root / VENV_PYTHON)),
        )
    )
    if result.code != 0:
        raise PreflightError(f"{remote.host} could not be read: {detail(result)}", PI_SECTION)
    unaskable = marked(result, "unaskable")
    if unaskable:
        raise PreflightError(refused_sudo(unaskable[0]), SUDO_SECTION)
    unreachable = marked(result, "unreachable")
    if unreachable:
        raise PreflightError(
            f"{unreachable[0]} cannot traverse {remote.root}, so its unit would be enabled and "
            "never start. A deployment checkout inside a login user's home is the usual cause",
            PI_SECTION,
        )
    missing = marked(result, "absent")
    if missing:
        raise PreflightError(f"{remote.root} holds no {', '.join(missing)}", PI_SECTION)
    refused = marked(result, "unreadable") + marked(result, "inexecutable")
    if refused:
        raise PreflightError(
            f"{'; '.join(refused)}: that user cannot use it, and its unit runs as that user, so "
            f"existence is not enough and the owner and the mode have to let {CHECKOUT} in",
            PI_SECTION,
        )
    shebang = marked(result, "unreachable-interpreter")
    if shebang:
        raise PreflightError(
            f"{shebang[0]}: that user cannot execute the interpreter named in the shebang of "
            "its entry point. The console script being executable is not enough: exec fails "
            "with 203/EXEC, and systemd reports that against the unit rather than against the "
            "interpreter. uv keeps a managed interpreter under $HOME unless "
            "UV_PYTHON_INSTALL_DIR says otherwise",
            PI_SECTION,
        )
    interpreter = marked(result, "interpreter")
    return (
        f"every unit user can traverse {remote.root}, read {' and '.join(DEPLOYED_FILES)} and "
        f"execute its own entry point among {', '.join(path for _, path in started)} via "
        f"{interpreter[0] if interpreter else 'no interpreter'} — permissions only, no contents"
    )


UNITS_SCRIPT: Final = """
system=$(systemctl is-system-running 2>/dev/null)
[ -n "$system" ] || system=unknown
echo "system $system"
for unit in {units}; do
    enabled=$(systemctl is-enabled "$unit" 2>/dev/null)
    [ -n "$enabled" ] || enabled=unknown
    active=$(systemctl show -p ActiveState --value "$unit" 2>/dev/null)
    sub=$(systemctl show -p SubState --value "$unit" 2>/dev/null)
    restarts=$(systemctl show -p NRestarts --value "$unit" 2>/dev/null)
    since=$(systemctl show -p ExecMainStartTimestamp --value "$unit" 2>/dev/null)
    [ -n "$since" ] || since=never
    echo "unit $unit $enabled $active/$sub restarts=$restarts since=$since"
done
"""


def check_units(remote: Remote) -> str:
    units = " ".join(shlex.quote(unit) for unit in platform_units())
    result = remote.remotely(UNITS_SCRIPT.format(units=units))
    if result.code != 0:
        raise PreflightError(f"systemd could not be read: {detail(result)}", PI_SECTION)
    facts = reported(result.out)
    system = next((value for key, value in facts if key == "system"), "unknown")
    lines = [value for key, value in facts if key == "unit"]
    states = "; ".join(lines) if lines else "no platform units are installed"
    return f"systemd is {system}; {states} — reported, not judged"


HOST_FILES_SCRIPT: Final = """
for pair in {pairs}; do
    installed=${{pair%%:*}}
    tracked=${{pair#*:}}
    if [ ! -e "$installed" ]; then echo "absent $installed"; continue; fi
    if [ ! -r "$installed" ]; then echo "unreadable $installed"; continue; fi
    if [ ! -r "$tracked" ]; then echo "untracked $installed"; continue; fi
    have=$(sha256sum < "$installed") || {{ echo "unreadable $installed"; continue; }}
    want=$(sha256sum < "$tracked") || {{ echo "untracked $installed"; continue; }}
    if [ -n "$have" ] && [ "$have" = "$want" ]; then
        echo "match $installed $have"
    else
        echo "drift $installed"
    fi
done
"""
REINSTALL: Final = "re-install it by hand"
REVISION: Final = "or run the preflight at a revision where the change to it has been installed"


def drifted(remote: Remote, file: HostFile, status: str) -> str:
    tracked = remote.root / file.tracked
    if status == "drift":
        return f"{file.installed} differs from {tracked} — {REINSTALL}, {REVISION}"
    if status == "absent":
        return f"{file.installed} is missing, so it cannot be compared with {tracked} — {REINSTALL}"
    if status == "unreadable":
        return (
            f"{file.installed} is unreadable as the operator, so it cannot be compared with "
            f"{tracked} — {REINSTALL} with the mode its section names"
        )
    if status == "untracked":
        return (
            f"{tracked} is missing from the checkout, so {file.installed} cannot be compared "
            "with it — run the preflight at a revision that tracks it"
        )
    return f"{file.installed} was not compared, so it is unknown rather than good — {REINSTALL}"


def check_host_files(remote: Remote) -> str:
    result = remote.remotely(
        HOST_FILES_SCRIPT.format(
            pairs=pairs([(file.installed, str(remote.root / file.tracked)) for file in HOST_FILES])
        )
    )
    if result.code != 0:
        raise PreflightError(f"{remote.host} could not be read: {detail(result)}", PI_SECTION)
    found: dict[str, tuple[str, str]] = {}
    for status, value in reported(result.out):
        installed, _, digest = value.partition(" ")
        found.setdefault(installed, (status, digest.strip()))
    matched: list[str] = []
    for file in HOST_FILES:
        status, digest = found.get(file.installed, ("", ""))
        if status != "match" or not digest:
            raise PreflightError(drifted(remote, file, status), file.section)
        matched.append(f"{file.installed} {digest[:SHORT_HASH]}")
    return (
        f"{len(HOST_FILES)} hand-installed files equal their tracked copies in {remote.root}: "
        f"{', '.join(matched)}"
    )


CHECKS: Final = (
    Check("ok", OPERATOR, check_ssh),
    Check("ok", OPERATOR, check_connection),
    Check("ok", OPERATOR, check_uv),
    Check("ok", OPERATOR, check_checkout),
    Check("ok", SERVICE, check_account),
    Check("ok", SERVICE, check_deployment),
    Check("note", SYSTEM, check_units),
    Check("ok", SYSTEM, check_host_files),
)
PRINCIPAL_WIDTH: Final = max(len(check.principal) for check in CHECKS) + 3


def parser() -> argparse.ArgumentParser:
    built = argparse.ArgumentParser(
        prog="pi_preflight",
        description=(
            "Check that this machine can reach the Raspberry Pi, that each unit user can "
            "reach what its unit reads and nothing another unit keeps, and that what is on "
            "the Pi is what the deploy path expects, before anything there is changed. Every "
            "line names the principal whose access it establishes."
        ),
    )
    built.add_argument("--host", default=os.environ.get(HOST_ENV), help=f"overrides {HOST_ENV}")
    built.add_argument("--root", default=os.environ.get(ROOT_ENV), help=f"overrides {ROOT_ENV}")
    return built


def main(
    argv: Sequence[str],
    run: Runner = run_command,
    resolve: Resolver = address_of,
) -> int:
    arguments = parser().parse_args(list(argv[1:]))
    host: str | None = arguments.host
    root: str | None = arguments.root
    unset = [name for name, value in ((HOST_ENV, host), (ROOT_ENV, root)) if not value]
    if unset or host is None or root is None:
        print(
            f"{' and '.join(unset)} unset and not given as a flag. Neither input has a "
            f"default, deliberately: see {cite(LAPTOP_SECTION)}.",
            file=sys.stderr,
        )
        return 2
    remote = Remote(host=host, root=PurePosixPath(root), run=run, resolve=resolve)
    for number, check in enumerate(CHECKS, start=1):
        principal = f"[{check.principal}]"
        try:
            line = check.run(remote)
        except PreflightError as error:
            sys.stdout.flush()
            print(f"{number} FAIL {principal:<{PRINCIPAL_WIDTH}}{error}", file=sys.stderr)
            print(f"       fix it under {cite(error.section)}", file=sys.stderr)
            return 1
        print(f"{number} {check.marker:<4} {principal:<{PRINCIPAL_WIDTH}}{line}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
