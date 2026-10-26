import asyncio
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import timedelta
from typing import Final

from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.profile import Profile

PROPERTIES: Final = (
    "Id",
    "LoadState",
    "ActiveState",
    "SubState",
    "NRestarts",
    "ExecMainStartTimestampMonotonic",
)
RUNNING: Final = frozenset({"active", "reloading"})


class UnitError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Observed:
    load: str
    active: str
    sub: str
    restarts: int | None
    uptime: timedelta | None


def arguments(names: Iterable[str]) -> list[str]:
    return [
        "systemctl",
        "show",
        "--no-pager",
        f"--property={','.join(PROPERTIES)}",
        *names,
    ]


def counted(value: str) -> int | None:
    return int(value) if value.isdecimal() else None


def uptime(started: str, active: str, now: float) -> timedelta | None:
    microseconds = counted(started)
    if not microseconds or active not in RUNNING:
        return None
    return timedelta(seconds=max(0.0, now - microseconds / 1_000_000))


def parse(output: str, now: float) -> dict[str, Observed]:
    observed: dict[str, Observed] = {}
    for block in output.split("\n\n"):
        values: dict[str, str] = {}
        for line in block.splitlines():
            key, separator, value = line.partition("=")
            if separator:
                values[key] = value
        name = values.get("Id")
        if not name:
            continue
        active = values.get("ActiveState", "")
        observed[name] = Observed(
            load=values.get("LoadState", ""),
            active=active,
            sub=values.get("SubState", ""),
            restarts=counted(values.get("NRestarts", "")),
            uptime=uptime(values.get("ExecMainStartTimestampMonotonic", ""), active, now),
        )
    return observed


async def run(profile: Profile, argv: list[str]) -> tuple[int, bytes]:
    require(Capability.SYSTEMD, profile)
    try:
        process = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError as error:
        raise CapabilityError(f"systemctl could not be started: {error}") from error
    output, _ = await process.communicate()
    return process.returncode or 0, output


async def show(
    profile: Profile, names: Iterable[str], clock: Callable[[], float] = time.monotonic
) -> dict[str, Observed]:
    status, output = await run(profile, arguments(names))
    if status != 0:
        raise UnitError(f"systemctl exited with {status}")
    return parse(output.decode("utf-8", errors="replace"), clock())
