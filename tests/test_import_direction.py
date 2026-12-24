from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

import pytest

SRC: Final = Path(__file__).resolve().parents[1] / "src"
CORE: Final = "home_platform"
ADDONS: Final = ("briefing_agent", "giveaway_agent", "home_platform.llm")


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


def is_addon(name: str) -> bool:
    return any(name == addon or name.startswith(f"{addon}.") for addon in ADDONS)


def addon_imports(path: Path, src: Path) -> list[str]:
    return sorted({name for name in imported(path, src) if is_addon(name)})


def core_modules(src: Path) -> list[Path]:
    return sorted(
        path for path in (src / CORE).rglob("*.py") if not is_addon(module_name(path, src))
    )


def core_violations(src: Path) -> dict[str, list[str]]:
    found = {module_name(path, src): addon_imports(path, src) for path in core_modules(src)}
    return {module: names for module, names in found.items() if names}


def tree(root: Path, files: dict[str, str]) -> Path:
    for relative, source in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    return root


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
        (
            "home_platform/ui/app.py",
            "from home_platform import llm\n",
            ["home_platform.llm"],
        ),
        (
            "home_platform/ui/app.py",
            "from home_platform.llm.router import Router\n",
            ["home_platform.llm.router", "home_platform.llm.router.Router"],
        ),
        ("home_platform/ui/app.py", "from .. import llm\n", ["home_platform.llm"]),
        (
            "home_platform/ui/app.py",
            "from ..llm.router import Router\n",
            ["home_platform.llm.router", "home_platform.llm.router.Router"],
        ),
        ("home_platform/ui/__init__.py", "from ..llm import *\n", ["home_platform.llm"]),
        ("home_platform/__init__.py", "from . import llm\n", ["home_platform.llm"]),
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
    assert addon_imports(src / relative, src) == found


@pytest.mark.parametrize(
    "source",
    [
        "import home_platform.bus\n",
        "from home_platform import bus, llm_free\n",
        "from .. import bus\n",
        "from ..llmish import thing\n",
        "import briefing_agents\n",
        "from . import llm\n",
    ],
)
def test_a_core_import_is_not_taken_for_an_addon(tmp_path: Path, source: str) -> None:
    src = tree(tmp_path, {"home_platform/ui/app.py": source})
    assert addon_imports(src / "home_platform/ui/app.py", src) == []


def test_a_module_inside_an_addon_is_not_core(tmp_path: Path) -> None:
    src = tree(
        tmp_path,
        {
            "home_platform/__init__.py": "",
            "home_platform/llm/router.py": "from briefing_agent import config\n",
            "home_platform/ui/app.py": "import home_platform.llm\n",
        },
    )
    assert core_violations(src) == {"home_platform.ui.app": ["home_platform.llm"]}


def test_core_imports_no_addon() -> None:
    assert len(core_modules(SRC)) > 50
    assert core_violations(SRC) == {}
