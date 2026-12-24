import argparse
import asyncio
import sys
from contextlib import suppress
from pathlib import Path

from home_platform.addons import AddonError, configured
from home_platform.boots.ledger import path as ledger_path
from home_platform.boots.running import Pi
from home_platform.bus.contracts import ServiceState, notification
from home_platform.bus.mqtt import MqttBus
from home_platform.bus.settings import BrokerSettings, broker_settings, broker_table
from home_platform.bus.topics import BusError
from home_platform.capabilities import describe
from home_platform.config_file import BrokerTable, ConfigFileError
from home_platform.logging import configure_logging, get_logger
from home_platform.notify.rules import load
from home_platform.notify.rules import path as rules_path
from home_platform.presence import announce, offline_will
from home_platform.profile import Profile, ProfileError, resolve
from home_platform.readiness import Keepalive, ready
from home_platform.registry import Registry
from home_platform.runtime import install_signal_handlers, run_until_complete, supervised
from home_platform.secrets import described
from home_platform.sentinel.boots import Boots
from home_platform.sentinel.boots import path as boot_path
from home_platform.sentinel.restarts import Restarts
from home_platform.sentinel.service import Sentinel, detail_of
from home_platform.sentinel.state import path as resume_path
from home_platform.sentinel.timers import LIMITS, spoken
from home_platform.sentinel.watch import CAP, CAP_WINDOW, REPEAT, SERVICE, UNIT


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="platform-sentinel")
    parser.add_argument("--config", type=Path, default=Path("config.toml"))
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--log-level", type=str, default=None)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    commands.add_parser("check-config")
    return parser


def check_config(profile: Profile, broker: BrokerTable, registry: Registry) -> int:
    rules = load(profile)
    print(f"profile     {profile}")
    print(f"broker      {broker.host}:{broker.port}")
    print(f"identifier  {SERVICE}")
    print(f"credentials {described(UNIT, profile)}")
    print(f"status      home/system/{SERVICE}/status, retained")
    print(f"alerts      {notification(SERVICE).path}, one per fault")
    print(f"watching    {detail_of(rules)}")
    print(f"rules       {rules_path(profile)}")
    print(f"cursor      {resume_path(profile)}")
    print(f"ledger      {ledger_path(profile)}, one alert per boot after a power loss or crash")
    print(f"reported    {boot_path(profile)}")
    print(f"collapse    repeats within {int(REPEAT.total_seconds()) // 60} minutes")
    print(f"cap         {CAP} per {int(CAP_WINDOW.total_seconds()) // 60} minutes")
    print(f"restarts    {', '.join(registry.watched)}")
    timers = (f"{name} within {spoken(limit)}" for name, limit in LIMITS.items())
    print(f"timers      {', '.join(timers)}")
    print(f"host        {describe(profile)}")
    return 0


def signal_ready() -> None:
    ready()


async def run(profile: Profile, broker: BrokerSettings, registry: Registry) -> int:
    log = get_logger("home_platform.sentinel")
    bus = MqttBus(broker, offline_will(SERVICE))
    stop = asyncio.Event()
    install_signal_handlers(stop)
    try:
        await bus.start()
    except BusError as error:
        log.error("the bus could not be reached", error=str(error))
        return 1
    sentinel = Sentinel(
        bus=bus,
        profile=profile,
        rules=rules_path(profile),
        resume=resume_path(profile),
        boots=Boots(ledger_path(profile), boot_path(profile), Pi(profile)),
        restarts=Restarts(registry.watched),
        keepalive=Keepalive(holds=lambda: bus.running),
    )
    try:
        if not await supervised(bus, stop, sentinel.run(stop, signal_ready)):
            log.error("the bus loop ended, so the sentinel stops for systemd to restart it")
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
        registry = configured(config)
        if arguments.command == "check-config":
            return check_config(profile, broker_table(config), registry)
        broker = broker_settings(
            SERVICE, profile, UNIT, config=config, env_file=Path(arguments.env_file)
        )
    except (AddonError, BusError, ConfigFileError) as error:
        print(error, file=sys.stderr)
        return 2
    return run_until_complete(run(profile, broker, registry))


if __name__ == "__main__":
    sys.exit(main())
