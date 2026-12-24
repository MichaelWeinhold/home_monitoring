import argparse
import os
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Final

from dotenv import dotenv_values

from home_platform.addons import known
from home_platform.profile import Profile
from home_platform.registry import Credential

ENV_KEY: Final = "CREDENTIALS_DIRECTORY"


class SecretsError(RuntimeError):
    pass


def environment(env_file: Path | None = None) -> dict[str, str]:
    sources: list[Mapping[str, str | None]] = []
    if env_file is not None and env_file.is_file():
        sources.append(dotenv_values(env_file))
    sources.append(os.environ)
    values: dict[str, str] = {}
    for source in sources:
        values.update({key: value for key, value in source.items() if value and value.strip()})
    return values


def declared(unit: str, names: Iterable[str]) -> tuple[Credential, ...]:
    registered = known().by_name.get(unit)
    granted = {} if registered is None else {c.name: c for c in registered.credentials}
    wanted = tuple(names)
    unknown = [name for name in wanted if name not in granted]
    if unknown:
        raise SecretsError(f"{unit} declares no credential {', '.join(unknown)} in the registry")
    return tuple(granted[name] for name in wanted)


def read(credential: Credential, directory: Path, unit: str) -> str | None:
    try:
        value = (directory / credential.name).read_text(encoding="utf-8").rstrip("\r\n")
    except FileNotFoundError:
        value = ""
    except UnicodeDecodeError:
        raise SecretsError(f"the credential {credential.name} of {unit} is not UTF-8") from None
    except OSError as error:
        raise SecretsError(
            f"the credential {credential.name} of {unit} could not be read: {error.strerror}"
        ) from None
    if value.strip():
        return value
    if credential.required:
        raise SecretsError(
            f"{unit} needs the credential {credential.name}, stored as {credential.store}, "
            "and systemd did not supply it"
        )
    return None


def from_directory(unit: str, credentials: tuple[Credential, ...]) -> dict[str, str]:
    root = os.environ.get(ENV_KEY, "").strip()
    if not root:
        raise SecretsError(f"{ENV_KEY} is not set, so {unit} was started without its credentials")
    found = {credential.name: read(credential, Path(root), unit) for credential in credentials}
    return {name: value for name, value in found.items() if value is not None}


def credentials(
    unit: str, names: Iterable[str], profile: Profile, env_file: Path | None = None
) -> dict[str, str]:
    wanted = declared(unit, names)
    if profile.is_production:
        return from_directory(unit, wanted)
    found = environment(env_file)
    return {
        credential.name: found[credential.env_key]
        for credential in wanted
        if credential.env_key in found
    }


def described(unit: str, profile: Profile) -> str:
    registered = known().by_name.get(unit)
    found = () if registered is None else registered.credentials
    names = (
        (credential.store if profile.is_production else credential.env_key)
        + ("" if credential.required else " (optional)")
        for credential in found
    )
    return ", ".join(names) or "none"


def required() -> tuple[str, ...]:
    stores = (
        credential.store
        for unit in known().units
        if unit.shipped
        for credential in unit.credentials
        if credential.required
    )
    return tuple(dict.fromkeys(stores))


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m home_platform.secrets")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("required")
    parser.parse_args()
    print("\n".join(required()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
