import argparse
import sys
from collections.abc import Callable
from functools import partial

from home_platform import host
from home_platform.boots import recorder
from home_platform.boots.ledger import LedgerError, path, read
from home_platform.capabilities import describe
from home_platform.journal.archive import Archiver, Boot, Retention, boots
from home_platform.logging import configure_logging
from home_platform.profile import Profile, ProfileError, layout, resolve


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="journal-archive")
    parser.add_argument("--log-level", type=str, default=None)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("boot")
    commands.add_parser("shutdown")
    commands.add_parser("run")
    commands.add_parser("snapshot")
    commands.add_parser("check-config")
    return parser


def ledger_of(profile: Profile) -> str:
    try:
        return f"{len(read(path(profile)).rows)} boots"
    except LedgerError as error:
        return f"unknown — {error}"


def up(profile: Profile) -> int:
    recorder.recorded(lambda: recorder.boot(profile))
    return 0


def down(profile: Profile) -> int:
    recorder.recorded(lambda: recorder.shutdown(profile))
    return 0


def archived(profile: Profile, archive: Callable[[], Boot | None]) -> int:
    done = archive()
    recorder.recorded(lambda: recorder.archive(profile, done is not None))
    return 0


def check_config(profile: Profile) -> int:
    directory = layout(profile).journal
    keep = Retention()
    archived = boots(directory)
    print(f"profile     {profile}")
    print(f"archive     {directory}")
    print(f"retention   {keep.keep_boots} boots, {keep.keep_megabytes} MB")
    print(f"archived    {len(archived)} boots, {sum(boot.size for boot in archived)} bytes")
    print(f"ledger      {path(profile)}, {ledger_of(profile)}")
    print(f"host        {describe(profile)}")
    return 0


def main() -> int:
    arguments = build_parser().parse_args()
    try:
        profile = resolve()
    except ProfileError as error:
        print(error, file=sys.stderr)
        return 2
    configure_logging(profile, arguments.log_level)
    if arguments.command == "check-config":
        return check_config(profile)
    if arguments.command == "boot":
        return up(profile)
    if arguments.command == "shutdown":
        return down(profile)
    archiver = Archiver(layout(profile).journal, Retention(), partial(host.boot, profile))
    if arguments.command == "snapshot":
        archiver.snapshot()
        return 0
    return archived(profile, archiver.run)


if __name__ == "__main__":
    sys.exit(main())
