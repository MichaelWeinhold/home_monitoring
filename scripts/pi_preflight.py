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

from home_platform.profile import PRODUCTION_STATE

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
SERVICE_USER: Final = "briefing"
SYSTEM: Final = "system"
DEPLOYED_FILES: Final = ("config.toml", ".env")
VENV_PYTHON: Final = ".venv/bin/python"
STATE_DIRECTORY: Final = PRODUCTION_STATE.as_posix()
UNIT_DIRECTORY: Final = Path(__file__).resolve().parents[1] / "deploy" / "systemd"
ROOT_PLACEHOLDER: Final = "__ROOT__"
EXEC_START: Final = re.compile(r"^ExecStart=(\S+)", re.MULTILINE)
STEPS: Final = "docs/MANUAL_STEPS.md"
LAPTOP_SECTION: Final = "Reaching the Pi from a laptop"
PI_SECTION: Final = "Raspberry Pi host"
SUDO_SECTION: Final = "SSH and sudo on the Pi"
NO_SUDO: Final = (
    f"whether {SERVICE_USER} may read what the unit reads is a question only the kernel "
    f"answers, and asking it needs sudo -n -u {SERVICE_USER} on the Pi. sudo refused "
    "without a password, so the answer is unknown rather than good — the allowlist has to "
    f"let the operator run true and test as {SERVICE_USER}"
)


@dataclass(frozen=True, slots=True)
class Result:
    code: int
    out: str
    err: str


Runner = Callable[[Sequence[str]], Result]
Resolver = Callable[[str], str]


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


def platform_units() -> list[str]:
    return sorted(
        unit.name for unit in (*UNIT_DIRECTORY.glob("*.service"), *UNIT_DIRECTORY.glob("*.timer"))
    )


def entry_points(root: PurePosixPath) -> list[str]:
    found: list[str] = []
    for unit in sorted(UNIT_DIRECTORY.glob("*.service")):
        body = unit.read_text(encoding="utf-8")
        if f"User={SERVICE_USER}" not in body.splitlines():
            continue
        started = EXEC_START.search(body)
        if started is None:
            raise PreflightError(f"{unit.name} in this repository names no ExecStart", PI_SECTION)
        found.append(started.group(1).replace(ROOT_PLACEHOLDER, str(root)))
    return found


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
if ! id {user} >/dev/null 2>&1; then echo "absent user {user}"; exit 0; fi
if ! sudo -n -u {user} true 2>/dev/null; then echo "unaskable sudo"; exit 0; fi
if [ ! -d {directory} ]; then
    echo "absent {directory}"
elif sudo -n -u {user} test -w {directory}; then
    echo "writable {directory}"
else
    echo "unwritable {directory}"
fi
"""


def check_account(remote: Remote) -> str:
    user = shlex.quote(SERVICE_USER)
    result = remote.remotely(
        ACCOUNT_SCRIPT.format(user=user, directory=shlex.quote(STATE_DIRECTORY))
    )
    if result.code != 0:
        raise PreflightError(f"{remote.host} could not be read: {detail(result)}", PI_SECTION)
    if marked(result, "unaskable"):
        raise PreflightError(NO_SUDO, SUDO_SECTION)
    missing = marked(result, "absent")
    if missing:
        raise PreflightError(f"{remote.host} has no {', '.join(missing)}", PI_SECTION)
    unwritable = marked(result, "unwritable")
    if unwritable:
        raise PreflightError(
            f"{SERVICE_USER} cannot write {', '.join(unwritable)} — install.sh creates it "
            f"owned by {SERVICE_USER}, so whatever made it did it another way",
            PI_SECTION,
        )
    return f"user {SERVICE_USER} exists and can write {STATE_DIRECTORY}"


DEPLOYMENT_SCRIPT: Final = """
if ! sudo -n -u {user} true 2>/dev/null; then echo "unaskable sudo"; exit 0; fi
if ! sudo -n -u {user} test -x {root}; then echo "unreachable {root}"; exit 0; fi
for path in {readable}; do
    if [ ! -e "$path" ]; then
        echo "absent $path"
    elif sudo -n -u {user} test -r "$path"; then
        echo "readable $path"
    else
        echo "unreadable $path"
    fi
done
for path in {executable}; do
    if [ ! -e "$path" ]; then
        echo "absent $path"
    elif sudo -n -u {user} test -x "$path"; then
        echo "executable $path"
    else
        echo "inexecutable $path"
    fi
done
interpreter=$(readlink -f {interpreter} 2>/dev/null || true)
if [ -z "$interpreter" ]; then
    echo "absent {interpreter}"
elif sudo -n -u {user} test -x "$interpreter"; then
    echo "interpreter $interpreter"
else
    echo "unreachable-interpreter $interpreter"
fi
"""


def check_deployment(remote: Remote) -> str:
    started = entry_points(remote.root)
    result = remote.remotely(
        DEPLOYMENT_SCRIPT.format(
            user=shlex.quote(SERVICE_USER),
            root=remote.quoted_root,
            readable=" ".join(shlex.quote(str(remote.root / name)) for name in DEPLOYED_FILES),
            executable=" ".join(shlex.quote(path) for path in started),
            interpreter=shlex.quote(str(remote.root / VENV_PYTHON)),
        )
    )
    if result.code != 0:
        raise PreflightError(f"{remote.host} could not be read: {detail(result)}", PI_SECTION)
    if marked(result, "unaskable"):
        raise PreflightError(NO_SUDO, SUDO_SECTION)
    if marked(result, "unreachable"):
        raise PreflightError(
            f"{SERVICE_USER} cannot traverse {remote.root}, so the unit would be enabled and "
            "never start. A deployment checkout inside a login user's home is the usual cause",
            PI_SECTION,
        )
    missing = marked(result, "absent")
    if missing:
        raise PreflightError(f"{remote.root} holds no {', '.join(missing)}", PI_SECTION)
    refused = marked(result, "unreadable") + marked(result, "inexecutable")
    if refused:
        raise PreflightError(
            f"{SERVICE_USER} cannot use {', '.join(refused)} — the unit runs as "
            f"{SERVICE_USER}, so existence is not enough and the owner and the mode have to "
            "let it in",
            PI_SECTION,
        )
    unreachable = marked(result, "unreachable-interpreter")
    if unreachable:
        raise PreflightError(
            f"{SERVICE_USER} cannot execute {unreachable[0]}, which is the interpreter named "
            f"in the shebang of {', '.join(started)}. The console script being executable is "
            "not enough: exec fails with 203/EXEC, and systemd reports that against the unit "
            "rather than against the interpreter. uv keeps a managed interpreter under $HOME "
            "unless UV_PYTHON_INSTALL_DIR says otherwise",
            PI_SECTION,
        )
    interpreter = marked(result, "interpreter")
    return (
        f"{SERVICE_USER} can traverse {remote.root}, read {' and '.join(DEPLOYED_FILES)} and "
        f"execute {', '.join(started)} via {interpreter[0] if interpreter else 'no interpreter'}"
        " — permissions only, no contents"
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


CHECKS: Final = (
    Check("ok", OPERATOR, check_ssh),
    Check("ok", OPERATOR, check_connection),
    Check("ok", OPERATOR, check_uv),
    Check("ok", OPERATOR, check_checkout),
    Check("ok", SERVICE_USER, check_account),
    Check("ok", SERVICE_USER, check_deployment),
    Check("note", SYSTEM, check_units),
)
PRINCIPAL_WIDTH: Final = max(len(check.principal) for check in CHECKS) + 3


def parser() -> argparse.ArgumentParser:
    built = argparse.ArgumentParser(
        prog="pi_preflight",
        description=(
            "Check that this machine can reach the Raspberry Pi, that the service user can "
            "reach what the unit reads, and that what is on the Pi is what the deploy path "
            "expects, before anything there is changed. Every line names the principal whose "
            "access it establishes."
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
            f'default, deliberately: see {STEPS}, "{LAPTOP_SECTION}".',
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
            print(f'       fix it under {STEPS}, "{error.section}"', file=sys.stderr)
            return 1
        print(f"{number} {check.marker:<4} {principal:<{PRINCIPAL_WIDTH}}{line}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
