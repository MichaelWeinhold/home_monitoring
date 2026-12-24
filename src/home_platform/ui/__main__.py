import argparse
import asyncio
import sys
from contextlib import suppress
from pathlib import Path

from home_platform.addons import AddonError, configured
from home_platform.audit import Audit
from home_platform.audit import path as audit_path
from home_platform.bus.contracts import ServiceState
from home_platform.bus.mqtt import MqttBus
from home_platform.bus.settings import BrokerSettings, broker_settings, broker_table
from home_platform.bus.topics import BusError
from home_platform.capabilities import describe
from home_platform.config_file import BrokerTable, ConfigFileError
from home_platform.logging import configure_logging, get_logger
from home_platform.notify.publisher import BusNotifier
from home_platform.notify.rules import path as rules_path
from home_platform.presence import announce, offline_will
from home_platform.profile import Profile, ProfileError, layout, resolve
from home_platform.readiness import Keepalive
from home_platform.registry import Registry
from home_platform.runtime import install_signal_handlers, run_until_complete, supervised
from home_platform.secrets import described
from home_platform.sleep.schedule import path
from home_platform.ui.app import build_app
from home_platform.ui.boots import Boots
from home_platform.ui.control import Controller
from home_platform.ui.frontend import Frontend
from home_platform.ui.journal import Journalctl
from home_platform.ui.monitor import Monitor
from home_platform.ui.notifications import Notifications
from home_platform.ui.parts import Parts
from home_platform.ui.power import Power
from home_platform.ui.server import HOST, PORT, SERVICE, UNIT, Server, serve, server_config
from home_platform.ui.status import StatusBoard
from home_platform.ui.units import Systemctl


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="platform-ui")
    parser.add_argument("--config", type=Path, default=Path("config.toml"))
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--log-level", type=str, default=None)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    commands.add_parser("check-config")
    return parser


def check_config(
    profile: Profile,
    broker: BrokerTable,
    power: Power,
    notifications: Notifications,
    registry: Registry,
) -> int:
    print(f"profile     {profile}")
    print(f"broker      {broker.host}:{broker.port}")
    print(f"identifier  {SERVICE}")
    print(f"credentials {described(UNIT, profile)}")
    print(f"listening   http://{HOST}:{PORT}")
    print(f"units       {', '.join(unit.name for unit in registry.units)}")
    print(f"frontend    {layout(profile).frontend}")
    print(f"schedule    {power.state}")
    print(f"rules       {notifications.state}")
    print(f"host        {describe(profile)}")
    return 0


async def run(
    profile: Profile,
    broker: BrokerSettings,
    power: Power,
    notifications: Notifications,
    registry: Registry,
) -> int:
    log = get_logger("home_platform.ui")
    board = StatusBoard()
    stop = asyncio.Event()

    async def link(unreachable: str | None) -> None:
        await board.link(unreachable)
        if unreachable is None:
            await announce(bus, SERVICE, ServiceState.ONLINE)

    bus = MqttBus(broker, offline_will(SERVICE), link)
    units = Systemctl(profile, registry.units)
    control = Controller(units, Audit(audit_path(profile)), BusNotifier(bus, SERVICE))
    monitor = Monitor(profile)
    parts = Parts(
        board, Journalctl(profile), power, units, control, monitor, notifications, Boots(profile)
    )
    app = build_app(parts, Frontend.read(layout(profile).frontend))

    async def closing() -> None:
        monitor.close()
        await board.close()

    install_signal_handlers(stop)
    try:
        await board.start(bus)
        unreachable = await bus.connect()
        if unreachable is not None:
            log.warning("the bus could not be reached", error=unreachable)
        log.info("platform ui ready", host=HOST, port=PORT)
        server = Server(server_config(app), Keepalive(holds=lambda: bus.running))
        if not await supervised(bus, stop, serve(server, stop, closing)):
            log.error("the bus loop ended, so the ui stops for systemd to restart it")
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
    power = Power(path(profile), config)
    notifications = Notifications(rules_path(profile))
    try:
        registry = configured(config)
        if arguments.command == "check-config":
            return check_config(profile, broker_table(config), power, notifications, registry)
        broker = broker_settings(
            SERVICE, profile, UNIT, config=config, env_file=Path(arguments.env_file)
        )
    except (AddonError, BusError, ConfigFileError) as error:
        print(error, file=sys.stderr)
        return 2
    return run_until_complete(run(profile, broker, power, notifications, registry))


if __name__ == "__main__":
    sys.exit(main())
