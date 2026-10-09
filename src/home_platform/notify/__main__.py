import argparse
import asyncio
import sys
from contextlib import suppress
from pathlib import Path

from home_platform.bus.contracts import ServiceState
from home_platform.bus.mqtt import MqttBus
from home_platform.bus.settings import BrokerSettings, broker_settings
from home_platform.bus.topics import BusError
from home_platform.capabilities import describe
from home_platform.logging import configure_logging, get_logger
from home_platform.notify.port import NotifyError
from home_platform.notify.service import NotifierService
from home_platform.notify.settings import SERVICE, NotifierSettings, notifier_settings
from home_platform.notify.telegram import TelegramSender
from home_platform.presence import announce, offline_will
from home_platform.profile import Profile, ProfileError, resolve
from home_platform.readiness import ready
from home_platform.runtime import install_signal_handlers, run_until_complete


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="platform-notifier")
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--log-level", type=str, default=None)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    commands.add_parser("check-config")
    return parser


def check_config(profile: Profile, broker: BrokerSettings, settings: NotifierSettings) -> int:
    print(f"profile     {profile}")
    print(f"broker      {broker.host}:{broker.port} as {broker.username or 'anonymous'}")
    print(f"identifier  {broker.identifier}")
    print(f"telegram    chat {settings.chat_id}, token of {len(settings.bot_token)} characters")
    print("topic       home/notify/telegram")
    print(f"host        {describe(profile)}")
    return 0


async def run(broker: BrokerSettings, settings: NotifierSettings) -> int:
    log = get_logger("home_platform.notify")
    bus = MqttBus(broker, offline_will(SERVICE))
    sender = TelegramSender(settings)
    stop = asyncio.Event()
    install_signal_handlers(stop)
    try:
        await bus.start()
    except BusError as error:
        log.error("the bus could not be reached", error=str(error))
        await sender.close()
        return 1
    try:
        unanswered = await sender.answered()
        if unanswered is not None:
            log.error("telegram did not answer, so the notifier is not ready", error=unanswered)
            return 1
        await NotifierService(bus, sender).start()
        ready()
        await stop.wait()
    finally:
        with suppress(BusError):
            await announce(bus, SERVICE, ServiceState.OFFLINE, "shutting down")
        await bus.stop()
        await sender.close()
    return 0


def main() -> int:
    arguments = build_parser().parse_args()
    try:
        profile = resolve()
    except ProfileError as error:
        print(error, file=sys.stderr)
        return 2
    configure_logging(profile, arguments.log_level)
    env_file = Path(arguments.env_file)
    try:
        broker = broker_settings(SERVICE, profile, env_file)
        settings = notifier_settings(env_file)
    except (BusError, NotifyError) as error:
        print(error, file=sys.stderr)
        return 2
    if arguments.command == "check-config":
        return check_config(profile, broker, settings)
    return run_until_complete(run(broker, settings))


if __name__ == "__main__":
    sys.exit(main())
