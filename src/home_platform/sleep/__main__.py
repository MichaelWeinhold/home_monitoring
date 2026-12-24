import argparse
import asyncio
import sys
from pathlib import Path

from home_platform.capabilities import describe
from home_platform.logging import configure_logging
from home_platform.profile import Profile, ProfileError, resolve
from home_platform.readiness import ready
from home_platform.runtime import install_signal_handlers, run_until_complete
from home_platform.sleep.enactor import PERIOD, Enactor, Systemd, Vigil, local
from home_platform.sleep.schedule import (
    MARGIN,
    Schedule,
    ScheduleError,
    awake_at,
    path,
    spoken,
    stored,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pi-sleep")
    parser.add_argument("--config", type=Path, default=Path("config.toml"))
    parser.add_argument("--log-level", type=str, default=None)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    commands.add_parser("check-config")
    return parser


def enactor(profile: Profile, config: Path) -> Enactor:
    return Enactor(profile, path(profile), config, Systemd(profile))


def window_of(schedule: Schedule | ScheduleError) -> str:
    if isinstance(schedule, ScheduleError):
        return f"unknown — {schedule}"
    window = schedule.sleep
    if window is None:
        return "none — the host never sleeps"
    days = " ".join(day.value[:3] for day in window.days)
    start = window.start.isoformat(timespec="minutes")
    end = window.end.isoformat(timespec="minutes")
    return f"{days} {start}-{end}"


def check_config(profile: Profile, config: Path) -> int:
    schedule = stored(profile)
    print(f"profile     {profile}")
    print(f"schedule    {path(profile)}")
    print(f"window      {window_of(schedule)}")
    print(f"margin      {int(MARGIN.total_seconds()) // 60} min")
    print(f"tick        every {int(PERIOD)} s, on the minute")
    try:
        awake = awake_at(config)
    except ScheduleError as error:
        print(f"awake at    {error}", file=sys.stderr)
        return 2
    print(f"awake at    {spoken(awake)} from [sleep] in {config}")
    if isinstance(schedule, ScheduleError):
        print("now         unknown — pi-sleep reads that file, this reader could not")
        print(f"host        {describe(profile)}")
        return 0
    covered = schedule.covered(awake)
    if covered:
        print(f"refused     the window covers {spoken(covered)}", file=sys.stderr)
        return 2
    wake = schedule.wake_at(local())
    standing = f"in a window until {wake.isoformat()}" if wake else "outside every window"
    print(f"now         {standing}")
    print(f"host        {describe(profile)}")
    return 0


async def run(enactor: Enactor) -> int:
    stop = asyncio.Event()
    install_signal_handlers(stop)
    ready()
    await Vigil(enactor).run(stop)
    return 0


def main() -> int:
    arguments = build_parser().parse_args()
    try:
        profile = resolve()
    except ProfileError as error:
        print(error, file=sys.stderr)
        return 2
    configure_logging(profile, arguments.log_level)
    config = Path(arguments.config)
    if arguments.command == "check-config":
        return check_config(profile, config)
    return run_until_complete(run(enactor(profile, config)))


if __name__ == "__main__":
    sys.exit(main())
