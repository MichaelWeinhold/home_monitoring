import argparse
import asyncio
import sys
import time
from contextlib import suppress
from pathlib import Path
from typing import Final

from home_platform.bus.contracts import TELEGRAM_NOTIFICATIONS, ServiceState
from home_platform.bus.mqtt import MqttBus
from home_platform.bus.settings import BrokerSettings, broker_settings, broker_table
from home_platform.bus.topics import BusError
from home_platform.capabilities import describe
from home_platform.config_file import BrokerTable, NotifierTable
from home_platform.logging import configure_logging, get_logger
from home_platform.notify.port import Channel, NotifyError, Unanswered
from home_platform.notify.service import NotifierService
from home_platform.notify.settings import (
    SERVICE,
    UNIT,
    NotifierSettings,
    notifier_settings,
    notifier_table,
)
from home_platform.notify.telegram import TelegramChannel
from home_platform.presence import announce, offline_will
from home_platform.profile import Profile, ProfileError, resolve
from home_platform.readiness import Keepalive, ready
from home_platform.runtime import install_signal_handlers, run_until_complete, watched
from home_platform.secrets import described

WINDOW: Final = 60.0
PAUSE: Final = 1.0
LONGEST_PAUSE: Final = 15.0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="platform-notifier")
    parser.add_argument("--config", type=Path, default=Path("config.toml"))
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--log-level", type=str, default=None)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    commands.add_parser("check-config")
    return parser


def check_config(profile: Profile, broker: BrokerTable, table: NotifierTable) -> int:
    print(f"profile     {profile}")
    print(f"broker      {broker.host}:{broker.port}")
    print(f"identifier  {SERVICE}")
    print(f"telegram    chat {table.chat_id}")
    print(f"credentials {described(UNIT, profile)}")
    print(f"topic       {TELEGRAM_NOTIFICATIONS.filter}")
    print(f"host        {describe(profile)}")
    return 0


async def answering(
    channel: Channel, stop: asyncio.Event, keepalive: Keepalive
) -> Unanswered | None:
    log = get_logger("home_platform.notify")
    deadline = time.monotonic() + WINDOW
    pause = PAUSE
    attempt = 1
    while not stop.is_set():
        unanswered = await channel.answered()
        if unanswered is None or unanswered.lasting:
            return unanswered
        left = deadline - time.monotonic()
        if left <= 0:
            return unanswered
        log.warning(
            "telegram did not answer yet, so the notifier asks again",
            attempt=attempt,
            error=unanswered.reason,
        )
        keepalive.beat()
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), min(pause, left))
        pause = min(pause * 2, LONGEST_PAUSE)
        attempt += 1
    return None


async def run(broker: BrokerSettings, settings: NotifierSettings) -> int:
    log = get_logger("home_platform.notify")
    bus = MqttBus(broker, offline_will(SERVICE), persistent=True)
    channel = TelegramChannel(settings)
    service = NotifierService(bus, (channel,))
    stop = asyncio.Event()
    install_signal_handlers(stop)
    await service.listen()
    try:
        await bus.start()
    except BusError as error:
        log.error("the bus could not be reached", error=str(error))
        await channel.close()
        return 1
    try:
        keepalive = Keepalive()
        unanswered = await answering(channel, stop, keepalive)
        if stop.is_set():
            return 0
        if unanswered is not None:
            log.error(
                "telegram did not answer, so the notifier is not ready",
                error=unanswered.reason,
            )
            return 1
        await service.start()
        ready()
        if not await watched(bus, stop, keepalive):
            log.error("the bus loop ended, so the notifier stops for systemd to restart it")
            return 1
    finally:
        with suppress(BusError):
            await announce(bus, SERVICE, ServiceState.OFFLINE, "shutting down")
        await bus.stop()
        await channel.close()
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
    env_file = Path(arguments.env_file)
    try:
        if arguments.command == "check-config":
            return check_config(profile, broker_table(config), notifier_table(config))
        broker = broker_settings(SERVICE, profile, UNIT, config=config, env_file=env_file)
        settings = notifier_settings(profile, config, env_file)
    except (BusError, NotifyError) as error:
        print(error, file=sys.stderr)
        return 2
    return run_until_complete(run(broker, settings))


if __name__ == "__main__":
    sys.exit(main())
