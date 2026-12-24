import argparse
import asyncio
import sys
from pathlib import Path
from typing import Final

from home_platform.addons import known
from home_platform.bus.acl import FEEDS, PROBE
from home_platform.bus.mqtt import (
    Attempt,
    Delivery,
    Reach,
    Verdict,
    attempt_connection,
    attempt_read,
    verdict,
)
from home_platform.bus.settings import CREDENTIAL, BrokerSettings, broker_settings, broker_table
from home_platform.bus.topics import BusError
from home_platform.config_file import BrokerTable
from home_platform.profile import Profile, ProfileError, resolve
from home_platform.secrets import described

EXIT: Final[dict[Verdict, int]] = {
    Verdict.ENFORCED: 0,
    Verdict.NOT_ENFORCED: 0,
    Verdict.LOCKED_OUT: 1,
    Verdict.UNREACHABLE: 2,
}
NOT_CONFINED: Final = 3

SUMMARY: Final[dict[Verdict, str]] = {
    Verdict.ENFORCED: "it enforces credentials, and this account is accepted",
    Verdict.NOT_ENFORCED: "it accepts anonymous clients, so it enforces nothing",
    Verdict.LOCKED_OUT: "it enforces credentials and refuses this account",
    Verdict.UNREACHABLE: "it could not be reached, so nothing is proven",
}


def broker_units() -> tuple[str, ...]:
    return tuple(
        unit.name
        for unit in known().units
        if any(credential.name == CREDENTIAL for credential in unit.credentials)
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m home_platform.bus")
    parser.add_argument("--config", type=Path, default=Path("config.toml"))
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    accounts = broker_units()
    parser.add_argument("--unit", choices=accounts, default=accounts[0])
    parser.add_argument("--confined", action="store_true")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check-config")
    commands.add_parser("check-broker")
    return parser


def credential_line(broker: BrokerSettings) -> str:
    if broker.is_anonymous:
        return "none, and this profile allows an anonymous broker"
    length = len(broker.password or "")
    return f"{broker.username}, with a password of {length} characters"


def report(label: str, attempt: Attempt) -> None:
    detail = f" — {attempt.detail}" if attempt.detail else ""
    print(f"{label:<11} {attempt.reach}{detail}")


def check_config(profile: Profile, broker: BrokerTable, unit: str) -> int:
    print(f"profile     {profile}")
    print(f"broker      {broker.host}:{broker.port}")
    print(f"credentials {described(unit, profile)}")
    return 0


def confinement(unit: str, delivery: Delivery) -> tuple[str, bool]:
    feed = FEEDS[PROBE]
    if delivery.reach is not Reach.ACCEPTED:
        return f"{feed} could not be read — {delivery.detail}", False
    granted = PROBE in known().by_name[unit].reads
    count = len(delivery.topics)
    if granted and count:
        return f"{feed} delivered {count} retained, as this account's grant says", True
    if granted:
        return f"{feed} delivered nothing, though this account holds a read grant", False
    if count:
        return f"{feed} delivered {count} retained to an account with no grant for it", False
    return f"{feed} delivered nothing, as this account holds no grant for it", True


async def check_broker(
    profile: Profile, broker: BrokerSettings, unit: str, *, confined: bool = False
) -> int:
    print(f"profile     {profile}")
    print(f"broker      {broker.host}:{broker.port}")
    print(f"credential  {credential_line(broker)}")
    if broker.is_anonymous:
        credential = await attempt_connection(broker, anonymous=True)
        anonymous = credential
    else:
        credential = await attempt_connection(broker)
        report(f"as {broker.username}", credential)
        anonymous = await attempt_connection(broker, anonymous=True)
    report("anonymous", anonymous)
    answer = verdict(credential, anonymous)
    print(f"verdict     {SUMMARY[answer]}")
    if answer is Verdict.NOT_ENFORCED and not broker.is_anonymous:
        print("            the credential this platform offers was ignored, not checked")
    if answer is Verdict.LOCKED_OUT and anonymous.reach is Reach.REFUSED:
        print("            every platform service on this Pi is refused, loopback included")
    if not confined or answer in (Verdict.LOCKED_OUT, Verdict.UNREACHABLE):
        return EXIT[answer]
    if answer is Verdict.NOT_ENFORCED:
        print("confined    no account is, since the broker accepts anonymous clients")
        return NOT_CONFINED
    line, holds = confinement(unit, await attempt_read(broker, FEEDS[PROBE]))
    print(f"confined    {line}")
    return EXIT[answer] if holds else NOT_CONFINED


def main() -> int:
    arguments = build_parser().parse_args()
    try:
        profile = resolve()
    except ProfileError as error:
        print(error, file=sys.stderr)
        return 2
    config = Path(arguments.config)
    try:
        if arguments.command == "check-config":
            return check_config(profile, broker_table(config), arguments.unit)
        broker = broker_settings(
            arguments.command,
            profile,
            arguments.unit,
            config=config,
            env_file=Path(arguments.env_file),
        )
    except BusError as error:
        print(error, file=sys.stderr)
        return 2
    return asyncio.run(check_broker(profile, broker, arguments.unit, confined=arguments.confined))


if __name__ == "__main__":
    sys.exit(main())
