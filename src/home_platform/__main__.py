import argparse
import sys
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

from home_platform.config_file import CORE, ConfigFileError, Ownership, ownership


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m home_platform")
    parser.add_argument("--config", type=Path, default=Path("config.toml"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check-config")
    return parser


def check_config(owned: Ownership) -> int:
    tables: defaultdict[str, list[str]] = defaultdict(list)
    for name, owner in owned.owners.items():
        tables[owner].append(name)
    print(f"enabled     {', '.join(owned.core.addons.enabled) or 'none'}")
    for owner in (CORE, *owned.core.addons.enabled):
        found = ", ".join(f"[{name}]" for name in tables[owner]) or "none"
        print(f"{owner:<11} {found}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    try:
        owned = ownership(Path(arguments.config))
    except ConfigFileError as error:
        print(error, file=sys.stderr)
        return 2
    return check_config(owned)


if __name__ == "__main__":
    sys.exit(main())
