import argparse
import sys
from pathlib import Path
from typing import Final

from home_platform.bus.settings import BrokerSettings, broker_settings
from home_platform.bus.topics import BusError
from home_platform.profile import Profile, ProfileError, resolve

IDENTIFIER: Final = "check-config"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m home_platform.bus")
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check-config")
    return parser


def check_config(profile: Profile, broker: BrokerSettings) -> int:
    print(f"profile     {profile}")
    print(f"broker      {broker.host}:{broker.port}")
    if broker.is_anonymous:
        print("credential  none, and this profile allows an anonymous broker")
    else:
        length = len(broker.password or "")
        print(f"credential  {broker.username}, with a password of {length} characters")
    return 0


def main() -> int:
    arguments = build_parser().parse_args()
    try:
        profile = resolve()
    except ProfileError as error:
        print(error, file=sys.stderr)
        return 2
    try:
        broker = broker_settings(IDENTIFIER, profile, Path(arguments.env_file))
    except BusError as error:
        print(error, file=sys.stderr)
        return 2
    return check_config(profile, broker)


if __name__ == "__main__":
    sys.exit(main())
