import argparse
import asyncio
import sys
from contextlib import suppress
from pathlib import Path

from home_platform.bus.contracts import NOTIFICATIONS, ServiceState
from home_platform.bus.mqtt import MqttBus
from home_platform.bus.settings import BrokerSettings, broker_settings, broker_table
from home_platform.bus.topics import BusError
from home_platform.capabilities import describe
from home_platform.config_file import BrokerTable, ChannelName, NotifierTable
from home_platform.logging import configure_logging, get_logger
from home_platform.notify.port import Channel, NotifyError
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
from home_platform.readiness import Keepalive, Unanswered, ready, until_answered
from home_platform.runtime import install_signal_handlers, run_until_complete, watched
from home_platform.secrets import described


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
    print(f"channels    {', '.join(table.channels)}")
    if ChannelName.TELEGRAM in table.channels and table.telegram is not None:
        print(f"telegram    chat {table.telegram.chat_id}")
    print(f"credentials {described(UNIT, profile)}")
    print(f"topic       {NOTIFICATIONS.filter}")
    print(f"host        {describe(profile)}")
    return 0


async def answering(
    channel: Channel, stop: asyncio.Event, keepalive: Keepalive
) -> Unanswered | None:
    log = get_logger("home_platform.notify")

    def retrying(attempt: int, unanswered: Unanswered) -> None:
        log.warning(
            "a channel did not answer yet, so the notifier asks again",
            channel=channel.name.value,
            attempt=attempt,
            error=unanswered.reason,
        )

    return await until_answered(channel.answered, stop, keepalive, retrying)


def chosen(settings: NotifierSettings) -> tuple[Channel, ...]:
    built: list[Channel] = []
    for name in settings.channels:
        if name is ChannelName.TELEGRAM:
            if settings.telegram is None:
                raise NotifyError("[notifier] channels chooses telegram without its settings")
            built.append(TelegramChannel(settings.telegram))
    return tuple(built)


async def closing(channels: tuple[Channel, ...]) -> None:
    for channel in channels:
        await channel.close()


async def run(broker: BrokerSettings, settings: NotifierSettings) -> int:
    log = get_logger("home_platform.notify")
    bus = MqttBus(broker, offline_will(SERVICE), persistent=True)
    channels = chosen(settings)
    service = NotifierService(bus, channels)
    stop = asyncio.Event()
    install_signal_handlers(stop)
    await service.listen()
    try:
        await bus.start()
    except BusError as error:
        log.error("the bus could not be reached", error=str(error))
        await closing(channels)
        return 1
    probing: asyncio.Task[None] | None = None
    try:
        keepalive = Keepalive()
        answers = await asyncio.gather(
            *(answering(channel, stop, keepalive) for channel in channels)
        )
        if stop.is_set():
            return 0
        down = {
            channel: unanswered.reason
            for channel, unanswered in zip(channels, answers, strict=True)
            if unanswered is not None
        }
        if len(down) == len(channels):
            log.error(
                "no channel answered, so the notifier is not ready",
                error="; ".join(f"{channel.name}: {reason}" for channel, reason in down.items()),
            )
            return 1
        await service.start(down)
        ready()
        probing = asyncio.create_task(service.probing(stop))
        if not await watched(bus, stop, keepalive):
            log.error("the bus loop ended, so the notifier stops for systemd to restart it")
            return 1
    finally:
        if probing is not None:
            probing.cancel()
            with suppress(asyncio.CancelledError):
                await probing
        with suppress(BusError):
            await announce(bus, SERVICE, ServiceState.OFFLINE, "shutting down")
        await bus.stop()
        await closing(channels)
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
