import argparse
import sys
from typing import Final

from home_platform.capabilities import Capability, CapabilityError, available, describe
from home_platform.logging import configure_logging
from home_platform.profile import Profile, ProfileError, resolve
from home_platform.wifi.recover import GRACE, WIFI, Nmcli, Outcome, Recoverer

FAULTS: Final = frozenset({Outcome.ABSENT, Outcome.UNCONFIGURED, Outcome.UNAVAILABLE})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pi-wifi")
    parser.add_argument("--log-level", type=str, default=None)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    commands.add_parser("check-config")
    return parser


def check_config(profile: Profile) -> int:
    print(f"profile     {profile}")
    print(f"grace       {int(GRACE.total_seconds())} s")
    print(f"host        {describe(profile)}")
    if not available(Capability.NETWORK, profile):
        print("wifi        unknown — networkmanager is asked only where network is yes")
        return 0
    nmcli = Nmcli(profile)
    try:
        devices = [device for device in nmcli.devices() if device.kind == WIFI]
        connections = nmcli.connections()
    except CapabilityError as error:
        print(f"wifi        {error}", file=sys.stderr)
        return 2
    for device in devices:
        print(f"device      {device.name} {device.state}")
    for connection in connections:
        print(f"connection  {connection.name} priority {connection.priority}")
    if not devices:
        print(f"refused     {Outcome.ABSENT.value}", file=sys.stderr)
        return 2
    if not connections:
        print(f"refused     {Outcome.UNCONFIGURED.value}", file=sys.stderr)
        return 2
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
    return 1 if Recoverer(Nmcli(profile)).tick() in FAULTS else 0


if __name__ == "__main__":
    sys.exit(main())
