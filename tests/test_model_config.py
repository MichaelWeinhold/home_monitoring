import importlib
import importlib.util
import inspect
import pkgutil
from collections.abc import Iterator
from pathlib import Path

from pydantic import BaseModel

from home_platform.config_file import AddonsTable, Table

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (ROOT / "src", *sorted(ROOT.glob("addons/*/src")))
PACKAGES = tuple(
    sorted(
        path.parent.name
        for src in SOURCES
        for path in src.glob("*/__init__.py")
        if importlib.util.find_spec(path.parent.name) is not None
    )
)


def module_names() -> Iterator[str]:
    for name in PACKAGES:
        package = importlib.import_module(name)
        yield name
        for info in pkgutil.walk_packages(package.__path__, f"{name}."):
            yield info.name


def models() -> list[type[BaseModel]]:
    found: list[type[BaseModel]] = []
    for name in module_names():
        module = importlib.import_module(name)
        for value in vars(module).values():
            if inspect.isclass(value) and issubclass(value, BaseModel) and value.__module__ == name:
                found.append(value)
    return found


def ours(cls: type) -> bool:
    return cls.__module__.split(".")[0] in PACKAGES


def stated(model: type[BaseModel]) -> bool:
    inherited = any(
        "extra" in base.model_config
        for base in model.__mro__
        if issubclass(base, BaseModel) and not ours(base)
    )
    return "extra" in model.model_config and not inherited


def named(model: type[BaseModel]) -> str:
    return f"{model.__module__}.{model.__qualname__}"


def test_the_walk_reaches_every_package_and_its_models() -> None:
    found = models()
    assert "home_platform" in PACKAGES
    assert {model.__module__.split(".")[0] for model in found} == set(PACKAGES)
    assert {Table, AddonsTable} <= set(found)


def test_every_model_states_extra() -> None:
    assert sorted(named(model) for model in models() if not stated(model)) == []


def test_extra_is_only_ever_forbid_or_ignore() -> None:
    assert {model.model_config.get("extra") for model in models()} <= {"forbid", "ignore"}
