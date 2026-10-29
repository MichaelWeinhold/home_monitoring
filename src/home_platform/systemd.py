import asyncio
import re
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
    "UnitFileState",
    "LastTriggerUSecMonotonic",
)
RUNNING: Final = frozenset({"active", "reloading"})
REASON_BYTES: Final = 4096
SPAN: Final = re.compile(r"(\d+(?:\.\d+)?)(y|month|w|d|h|min|s|ms|us|µs|μs)")
SCALE: Final = {
    "y": timedelta(seconds=31_557_600),
    "month": timedelta(seconds=2_629_800),
    "w": timedelta(weeks=1),
    "d": timedelta(days=1),
    "h": timedelta(hours=1),
    "min": timedelta(minutes=1),
    "s": timedelta(seconds=1),
    "ms": timedelta(milliseconds=1),
    "us": timedelta(microseconds=1),
    "µs": timedelta(microseconds=1),
    "μs": timedelta(microseconds=1),
}


class UnitError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Observed:
    load: str
    active: str
    sub: str
    restarts: int | None
    uptime: timedelta | None
    file: str = ""
    idle: timedelta | None = None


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


def span(value: str) -> timedelta | None:
    if value.isdecimal():
        return timedelta(microseconds=int(value))
    parts = value.split()
    total = timedelta()
    for part in parts:
        match = SPAN.fullmatch(part)
        if match is None:
            return None
        total += float(match.group(1)) * SCALE[match.group(2)]
    return total if parts else None


def idle(triggered: str | None, now: float) -> timedelta | None:
    if triggered is None:
        return None
    since = span(triggered)
    if since is None:
        return None
    return max(timedelta(), timedelta(seconds=now) - since)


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
            file=values.get("UnitFileState", ""),
            idle=idle(values.get("LastTriggerUSecMonotonic"), now),
        )
    return observed


def reason(error: bytes) -> str:
    return error[:REASON_BYTES].decode("utf-8", errors="replace").strip()


def headline(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


async def run(profile: Profile, argv: list[str]) -> tuple[int, bytes, str]:
    require(Capability.SYSTEMD, profile)
    try:
        process = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as error:
        raise CapabilityError(f"systemctl could not be started: {error}") from error
    output, complaint = await process.communicate()
    return process.returncode or 0, output, reason(complaint)


async def show(
    profile: Profile, names: Iterable[str], clock: Callable[[], float] = time.monotonic
) -> dict[str, Observed]:
    status, output, complaint = await run(profile, arguments(names))
    if status != 0:
        detail = f": {complaint}" if complaint else ""
        raise UnitError(f"systemctl exited with {status}{detail}")
    return parse(output.decode("utf-8", errors="replace"), clock())
