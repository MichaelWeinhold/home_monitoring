import argparse
import asyncio
import sys
from contextlib import suppress
from pathlib import Path

from home_platform.bus.acl import FEEDS
from home_platform.bus.contracts import ServiceState, notification
from home_platform.bus.mqtt import MqttBus
from home_platform.bus.settings import BrokerSettings, broker_settings, broker_table
from home_platform.bus.topics import BusError
from home_platform.config_file import (
    BrokerTable,
    ConfigFileError,
    ReadingsTable,
    ReadingThreshold,
    section,
)
from home_platform.logging import configure_logging, get_logger
from home_platform.notify.rules import path as rules_path
from home_platform.presence import announce, offline_will
from home_platform.profile import Profile, ProfileError, resolve
from home_platform.readiness import Keepalive, ready
from home_platform.readings.watch import SERVICE, UNIT, Watch
from home_platform.registry import Feed
from home_platform.runtime import install_signal_handlers, run_until_complete, watched
from home_platform.secrets import described

TABLE = "readings"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="platform-readings")
    parser.add_argument("--config", type=Path, default=Path("config.toml"))
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--log-level", type=str, default=None)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    commands.add_parser("check-config")
    return parser


def bounds(threshold: ReadingThreshold) -> str:
    sides = [
        f"{side} {value}"
        for side, value in (("below", threshold.below), ("above", threshold.above))
        if value is not None
    ]
    return f"{threshold.quantity} {' or '.join(sides)}"


def check_config(profile: Profile, broker: BrokerTable, table: ReadingsTable) -> int:
    print(f"profile     {profile}")
    print(f"broker      {broker.host}:{broker.port}")
    print(f"identifier  {SERVICE}")
    print(f"credentials {described(UNIT, profile)}")
    print(f"topics      {', '.join(FEEDS[Feed.READINGS])}")
    print(f"alerts      {notification(SERVICE).path}")
    if not table.threshold:
        print("thresholds  none, so only a contact that opens or closes is raised")
    for threshold in table.threshold:
        print(f"threshold   {bounds(threshold)}")
    print(f"rules       {rules_path(profile)}")
    return 0


async def run(profile: Profile, broker: BrokerSettings, table: ReadingsTable) -> int:
    log = get_logger("home_platform.readings")
    bus = MqttBus(broker, offline_will(SERVICE))
    stop = asyncio.Event()
    install_signal_handlers(stop)
    await Watch(table, bus, rules_path(profile)).start()
    try:
        await bus.start()
    except BusError as error:
        log.error("the bus could not be reached", error=str(error))
        return 1
    try:
        ready()
        with suppress(BusError):
            await announce(bus, SERVICE, ServiceState.ONLINE, "watching the sensor readings")
        if not await watched(bus, stop, Keepalive(holds=lambda: bus.running)):
            log.error("the bus loop ended, so readings stops for systemd to restart it")
            return 1
    finally:
        with suppress(BusError):
            await announce(bus, SERVICE, ServiceState.OFFLINE, "shutting down")
        await bus.stop()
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
    try:
        table = section(config, TABLE, ReadingsTable)
        if arguments.command == "check-config":
            return check_config(profile, broker_table(config), table)
        broker = broker_settings(
            SERVICE, profile, UNIT, config=config, env_file=Path(arguments.env_file)
        )
    except (BusError, ConfigFileError) as error:
        print(error, file=sys.stderr)
        return 2
    return run_until_complete(run(profile, broker, table))


if __name__ == "__main__":
    sys.exit(main())
