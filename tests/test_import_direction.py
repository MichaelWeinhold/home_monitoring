from __future__ import annotations

import ast
import re
import sys
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, distribution, packages_distributions
from pathlib import Path
from typing import Final

import pytest

ROOT: Final = Path(__file__).resolve().parents[1]
CORE: Final = "home_platform"
GROUP: Final = "home_monitoring.addons"
REQUIREMENT: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def normalised(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def project(directory: Path) -> dict[str, object]:
    with (directory / "pyproject.toml").open("rb") as file:
        return tomllib.load(file)


def table(document: Mapping[str, object], *keys: str) -> dict[str, object]:
    found: object = document
    for key in keys:
        found = found.get(key, {}) if isinstance(found, dict) else {}
    assert isinstance(found, dict), ".".join(keys)
    return found


def strings(value: object) -> list[str]:
    assert isinstance(value, list), value
    assert all(isinstance(item, str) for item in value), value
    return [str(item) for item in value]


def packages(directory: Path) -> tuple[str, ...]:
    src = directory / "src"
    return tuple(sorted(path.parent.name for path in src.glob("*/__init__.py")))


@dataclass(frozen=True, slots=True)
class Member:
    directory: Path
    name: str
    packages: tuple[str, ...]
    declared: frozenset[str]


def member(directory: Path) -> Member:
    document = project(directory)
    meta = table(document, "project")
    name = meta.get("name")
    assert isinstance(name, str), directory
    declared: set[str] = set()
    for requirement in strings(meta.get("dependencies", [])):
        matched = REQUIREMENT.match(requirement)
        assert matched is not None, requirement
        declared.add(normalised(matched.group(0)))
    return Member(directory, normalised(name), packages(directory), frozenset(declared))


def members(root: Path) -> list[Member]:
    patterns = strings(table(project(root), "tool", "uv", "workspace").get("members", []))
    found = {
        directory
        for pattern in patterns
        for directory in root.glob(pattern)
        if (directory / "pyproject.toml").is_file()
    }
    return [member(directory) for directory in sorted(found)]


def resident(root: Path) -> tuple[str, ...]:
    points = table(project(root), "project", "entry-points", GROUP)
    return tuple(sorted({str(value).split(":")[0].split(".")[0] for value in points.values()}))


def addon_packages(root: Path) -> tuple[str, ...]:
    return tuple(sorted({*resident(root), *(name for m in members(root) for name in m.packages)}))


def workspace_providers(root: Path) -> dict[str, list[str]]:
    core = normalised(str(table(project(root), "project")["name"]))
    providers: dict[str, list[str]] = {name: [core] for name in packages(root)}
    providers.update({name: [] for name in resident(root)})
    for found in members(root):
        providers.update({name: [found.name] for name in found.packages})
    return providers


def module_name(path: Path, src: Path) -> str:
    parts = list(path.relative_to(src).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def is_package(path: Path) -> bool:
    return path.name == "__init__.py"


def base_of(node: ast.ImportFrom, module: str, package: bool) -> str:
    if node.level == 0:
        return node.module or ""
    parts = module.split(".")
    if not package:
        parts.pop()
    parts = parts[: len(parts) - (node.level - 1)]
    if node.module:
        parts.append(node.module)
    return ".".join(parts)


def imported(path: Path, src: Path) -> list[str]:
    module = module_name(path, src)
    package = is_package(path)
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = base_of(node, module, package)
            names.append(base)
            names.extend(f"{base}.{alias.name}" for alias in node.names if alias.name != "*")
    return names


def is_addon(name: str, addons: Sequence[str]) -> bool:
    return any(name == addon or name.startswith(f"{addon}.") for addon in addons)


def addon_imports(path: Path, src: Path, addons: Sequence[str]) -> list[str]:
    return sorted({name for name in imported(path, src) if is_addon(name, addons)})


def core_violations(src: Path, addons: Sequence[str]) -> dict[str, list[str]]:
    found = {
        module_name(path, src): addon_imports(path, src, addons)
        for path in sorted((src / CORE).rglob("*.py"))
    }
    return {module: names for module, names in found.items() if names}


def undeclared(found: Member, providers: Mapping[str, Sequence[str]]) -> dict[str, list[str]]:
    src = found.directory / "src"
    result: dict[str, list[str]] = {}
    for path in sorted(src.rglob("*.py")):
        tops = {name.split(".")[0] for name in imported(path, src)}
        missing = sorted(
            top
            for top in tops
            if top not in sys.stdlib_module_names
            and top not in found.packages
            and top != "__future__"
            and not {normalised(name) for name in providers.get(top, ())} & found.declared
        )
        if missing:
            result[module_name(path, src)] = missing
    return result


def tree(root: Path, files: dict[str, str]) -> Path:
    for relative, source in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    return root


WORKSPACE: Final = {
    "pyproject.toml": (
        '[project]\nname = "home-monitoring"\n\n'
        '[project.entry-points."home_monitoring.addons"]\n'
        'briefing = "briefing_agent.addon:ADDON"\n\n'
        '[tool.uv.workspace]\nmembers = ["addons/*"]\n'
    ),
    "src/home_platform/__init__.py": "",
    "src/briefing_agent/__init__.py": "",
    "addons/llm/pyproject.toml": (
        '[project]\nname = "home-llm"\ndependencies = ["home-monitoring", "httpx>=0.28.1"]\n'
    ),
    "addons/llm/src/home_llm/__init__.py": "",
    "addons/notes/README.md": "",
}

ADDONS: Final = ("briefing_agent", "giveaway_agent", "home_llm")


def test_the_add_on_packages_come_from_the_members_and_the_root_s_entry_points(
    tmp_path: Path,
) -> None:
    root = tree(tmp_path, WORKSPACE)

    assert [found.name for found in members(root)] == ["home-llm"]
    assert addon_packages(root) == ("briefing_agent", "home_llm")


def test_this_workspace_s_add_on_packages() -> None:
    assert addon_packages(ROOT) == ADDONS


def test_a_member_declares_what_its_pyproject_names() -> None:
    (llm,) = [found for found in members(ROOT) if found.name == "home-llm"]

    assert llm.packages == ("home_llm",)
    assert {"home-monitoring", "httpx", "pydantic"} <= llm.declared


def test_the_giveaway_triage_is_a_member_that_declares_only_core_and_its_two_packages() -> None:
    (giveaways,) = [found for found in members(ROOT) if found.name == "home-giveaways"]

    assert giveaways.packages == ("giveaway_agent",)
    assert giveaways.declared == {"home-monitoring", "httpx", "pydantic"}


@pytest.mark.parametrize(
    ("relative", "source", "found"),
    [
        ("home_platform/ui/app.py", "import briefing_agent\n", ["briefing_agent"]),
        (
            "home_platform/ui/app.py",
            "import giveaway_agent.triage as triage\n",
            ["giveaway_agent.triage"],
        ),
        (
            "home_platform/ui/app.py",
            "from briefing_agent.config import Config\n",
            ["briefing_agent.config", "briefing_agent.config.Config"],
        ),
        ("home_platform/ui/app.py", "import home_llm\n", ["home_llm"]),
        (
            "home_platform/ui/app.py",
            "from home_llm.router import Router\n",
            ["home_llm.router", "home_llm.router.Router"],
        ),
        ("home_platform/ui/__init__.py", "from home_llm import *\n", ["home_llm"]),
        (
            "home_platform/ui/app.py",
            "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import briefing_agent\n",
            ["briefing_agent"],
        ),
        (
            "home_platform/ui/app.py",
            "def load() -> None:\n    import giveaway_agent\n",
            ["giveaway_agent"],
        ),
    ],
)
def test_an_addon_import_in_any_form_is_found(
    tmp_path: Path, relative: str, source: str, found: list[str]
) -> None:
    src = tree(tmp_path, {relative: source})
    assert addon_imports(src / relative, src, ADDONS) == found


@pytest.mark.parametrize(
    "source",
    [
        "import home_platform.bus\n",
        "from home_platform import bus, llm\n",
        "from .. import bus\n",
        "from ..llm import thing\n",
        "import briefing_agents\n",
        "import home_llms\n",
        "from . import home_llm\n",
    ],
)
def test_a_core_import_is_not_taken_for_an_addon(tmp_path: Path, source: str) -> None:
    src = tree(tmp_path, {"home_platform/ui/app.py": source})
    assert addon_imports(src / "home_platform/ui/app.py", src, ADDONS) == []


def test_only_core_s_own_modules_are_walked(tmp_path: Path) -> None:
    src = tree(
        tmp_path,
        {
            "home_platform/__init__.py": "",
            "home_platform/ui/app.py": "import home_llm\n",
            "briefing_agent/config.py": "import home_llm\n",
        },
    )
    assert core_violations(src, ADDONS) == {"home_platform.ui.app": ["home_llm"]}


def test_core_imports_no_addon() -> None:
    src = ROOT / "src"
    assert len(list((src / CORE).rglob("*.py"))) > 50
    assert core_violations(src, addon_packages(ROOT)) == {}


PROVIDERS: Final = {
    "httpx": ["httpx"],
    "pydantic": ["pydantic"],
    "pydantic_core": ["pydantic-core"],
}


@pytest.mark.parametrize(
    ("source", "missing"),
    [
        ("import json\nimport httpx\n", []),
        ("from home_platform.validation import complaints\n", []),
        ("from . import router\nfrom .port import Payload\n", []),
        ("from __future__ import annotations\n", []),
        ("import pydantic\n", ["pydantic"]),
        ("from pydantic_core import Url\n", ["pydantic_core"]),
        ("import briefing_agent\n", ["briefing_agent"]),
        ("import home_notes\n", ["home_notes"]),
        ("def lazy() -> None:\n    import yaml\n", ["yaml"]),
    ],
)
def test_an_add_on_importing_what_it_does_not_declare_is_found(
    tmp_path: Path, source: str, missing: list[str]
) -> None:
    root = tree(tmp_path, {**WORKSPACE, "addons/llm/src/home_llm/router.py": source})
    (llm,) = members(root)
    providers = {**PROVIDERS, **workspace_providers(root)}

    found = undeclared(llm, providers)

    assert found == ({"home_llm.router": missing} if missing else {})


@pytest.mark.parametrize("found", members(ROOT), ids=lambda found: found.name)
def test_every_add_on_imports_only_what_its_pyproject_declares(found: Member) -> None:
    try:
        distribution(found.name)
    except PackageNotFoundError:
        pytest.skip(f"{found.name} is not synced here; the run with every add-on checks it")
    providers = {**packages_distributions(), **workspace_providers(ROOT)}

    assert undeclared(found, providers) == {}
