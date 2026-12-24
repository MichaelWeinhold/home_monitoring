import tomllib
from pathlib import Path

from home_platform.addons import installed

REPO = Path(__file__).resolve().parents[1]


def addon_deploy(addon: str) -> Path:
    return REPO / "addons" / addon / "deploy"


DEPLOYS = (
    REPO / "deploy",
    *(addon_deploy(name) for name in sorted(installed()) if addon_deploy(name).is_dir()),
)


def unit_file(name: str) -> Path:
    [path] = [
        deploy / "systemd" / name for deploy in DEPLOYS if (deploy / "systemd" / name).is_file()
    ]
    return path


def unit_files(pattern: str = "*") -> list[Path]:
    return sorted(
        (path for deploy in DEPLOYS for path in (deploy / "systemd").glob(pattern)),
        key=lambda path: path.name,
    )


def drop_ins(directory: str) -> list[Path]:
    return sorted(
        (path for deploy in DEPLOYS for path in (deploy / directory).glob("*")),
        key=lambda path: path.name,
    )


def scripts() -> frozenset[str]:
    projects = (REPO / "pyproject.toml", *sorted(REPO.glob("addons/*/pyproject.toml")))
    return frozenset(
        name
        for project in projects
        for name in tomllib.loads(project.read_text(encoding="utf-8"))["project"].get("scripts", {})
    )
