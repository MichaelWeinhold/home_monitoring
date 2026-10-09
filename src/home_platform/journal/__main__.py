import argparse
import sys

from home_platform.capabilities import describe
from home_platform.journal.archive import Archiver, Journald, Retention, boots
from home_platform.logging import configure_logging
from home_platform.profile import Profile, ProfileError, layout, resolve


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="journal-archive")
    parser.add_argument("--log-level", type=str, default=None)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    commands.add_parser("check-config")
    return parser


def check_config(profile: Profile) -> int:
    directory = layout(profile).journal
    keep = Retention()
    archived = boots(directory)
    print(f"profile     {profile}")
    print(f"archive     {directory}")
    print(f"retention   {keep.keep_boots} boots, {keep.keep_megabytes} MB")
    print(f"archived    {len(archived)} boots, {sum(boot.size for boot in archived)} bytes")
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
    Archiver(layout(profile).journal, Retention(), Journald(profile)).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
