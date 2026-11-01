import argparse
import asyncio
import sys
from contextlib import suppress
from pathlib import Path

from home_platform.bus.contracts import ServiceState
from home_platform.bus.mqtt import MqttBus
from home_platform.bus.settings import BrokerSettings, broker_settings, broker_table
from home_platform.bus.topics import BusError
from home_platform.capabilities import CapabilityError, describe
from home_platform.config_file import BrokerTable
from home_platform.logging import configure_logging, get_logger
from home_platform.metrics.forecast import DAYS, HORIZON, WINDOW, Alarm
from home_platform.metrics.sampler import BATCH, SERVICE, UNIT, Pi, Sampler
from home_platform.metrics.store import INTERVAL, KEPT, Store, path
from home_platform.notify.rules import path as rules_path
from home_platform.presence import announce, offline_will
from home_platform.profile import Profile, ProfileError, layout, resolve
from home_platform.readiness import Keepalive, ready
from home_platform.registry import METRICS_UNIT
from home_platform.runtime import install_signal_handlers, run_until_complete, supervised
from home_platform.secrets import described


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="platform-metrics")
    parser.add_argument("--config", type=Path, default=Path("config.toml"))
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--log-level", type=str, default=None)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    commands.add_parser("check-config")
    return parser


def check_config(profile: Profile, broker: BrokerTable) -> int:
    print(f"profile     {profile}")
    print(f"broker      {broker.host}:{broker.port}")
    print(f"identifier  {SERVICE}")
    print(f"credentials {described(UNIT, profile)}")
    print(f"status      home/system/{SERVICE}/status, retained")
    print(f"series      {path(profile)}")
    print(f"sample      every {int(INTERVAL.total_seconds())} s, committed every {BATCH}")
    print(f"kept        {KEPT.days} days")
    print(f"forecast    {WINDOW.days} days of storage, {DAYS} at least, warns within {HORIZON:.0f}")
    print(f"host        {describe(profile)}")
    return 0


async def run(profile: Profile, broker: BrokerSettings) -> int:
    log = get_logger("home_platform.metrics")
    store = Store(path(profile))
    try:
        sampler = Sampler.started(profile, store, Pi(profile, layout(profile).state(METRICS_UNIT)))
    except CapabilityError as error:
        log.error("the host cannot be sampled", reason=str(error))
        return 1
    bus = MqttBus(broker, offline_will(SERVICE))
    stop = asyncio.Event()
    install_signal_handlers(stop)
    try:
        await bus.start()
    except BusError as error:
        log.error("the bus could not be reached", error=str(error))
        return 1
    try:
        with store.held():
            ready()
            with suppress(BusError):
                await announce(bus, SERVICE, ServiceState.ONLINE, "sampling the host once a minute")
            sampler.keepalive = Keepalive(holds=lambda: bus.running)
            work = asyncio.gather(
                sampler.run(stop), Alarm(store, bus, rules_path(profile)).run(stop)
            )
            if not await supervised(bus, stop, work):
                log.error("the bus loop ended, so metrics stops for systemd to restart it")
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
        if arguments.command == "check-config":
            return check_config(profile, broker_table(config))
        broker = broker_settings(
            SERVICE, profile, UNIT, config=config, env_file=Path(arguments.env_file)
        )
    except BusError as error:
        print(error, file=sys.stderr)
        return 2
    return run_until_complete(run(profile, broker))


if __name__ == "__main__":
    sys.exit(main())
