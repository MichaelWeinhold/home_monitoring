import argparse
import sys
from pathlib import Path

from home_platform.bus.contracts import ServiceState, notification
from home_platform.bus.mqtt import MqttBus
from home_platform.bus.settings import BrokerSettings, broker_settings, broker_table
from home_platform.bus.topics import BusError
from home_platform.capabilities import CapabilityError, describe
from home_platform.config_file import BrokerTable
from home_platform.logging import configure_logging, get_logger
from home_platform.profile import Profile, ProfileError, resolve
from home_platform.runtime import run_until_complete
from home_platform.secrets import described
from home_platform.updates import sent
from home_platform.updates.reader import EEPROM, QUERY, UPGRADABLE, Paths, Shell
from home_platform.updates.sent import REMIND_AFTER
from home_platform.updates.service import UpdatesService
from home_platform.updates.state import SERVICE, STALE_AFTER, UNIT


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="platform-updates")
    parser.add_argument("--config", type=Path, default=Path("config.toml"))
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--log-level", type=str, default=None)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    commands.add_parser("check-config")
    return parser


def check_config(profile: Profile, broker: BrokerTable, paths: Paths) -> int:
    print(f"profile     {profile}")
    print(f"broker      {broker.host}:{broker.port}")
    print(f"identifier  {SERVICE}")
    print(f"credentials {described(UNIT, profile)}")
    print(f"status      home/system/{SERVICE}/status, retained")
    print(
        f"alerts      {notification(SERVICE).path}, when what is due changes, "
        f"and every {REMIND_AFTER.days} days while it stays due"
    )
    print(f"record      {sent.path(profile)}")
    print(f"stale after {STALE_AFTER.days} days")
    print(f"history     {paths.history}")
    print(f"stamp       {paths.stamp}")
    print(f"flag        {paths.flag}")
    print(f"reads       {' | '.join(' '.join(one) for one in (UPGRADABLE, QUERY, EEPROM))}")
    print(f"host        {describe(profile)}")
    return 0


async def run(profile: Profile, broker: BrokerSettings, paths: Paths) -> int:
    log = get_logger("home_platform.updates")
    bus = MqttBus(broker)
    try:
        await bus.start()
    except BusError as error:
        log.error("the bus could not be reached", error=str(error))
        return 1
    try:
        state = await UpdatesService(bus, profile, Shell(profile), sent.path(profile), paths).tick()
    except CapabilityError as error:
        log.error("the host cannot be read on this profile", error=str(error))
        return 1
    finally:
        await bus.stop()
    return 0 if state is ServiceState.ONLINE else 1


def main() -> int:
    arguments = build_parser().parse_args()
    try:
        profile = resolve()
    except ProfileError as error:
        print(error, file=sys.stderr)
        return 2
    configure_logging(profile, arguments.log_level)
    paths = Paths()
    config = Path(arguments.config)
    try:
        if arguments.command == "check-config":
            return check_config(profile, broker_table(config), paths)
        broker = broker_settings(
            SERVICE, profile, UNIT, config=config, env_file=Path(arguments.env_file)
        )
    except BusError as error:
        print(error, file=sys.stderr)
        return 2
    return run_until_complete(run(profile, broker, paths))


if __name__ == "__main__":
    sys.exit(main())
