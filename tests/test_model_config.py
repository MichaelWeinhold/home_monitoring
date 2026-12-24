import importlib
import inspect
import pkgutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import BaseModel

from giveaway_agent import auth, graph
from home_llm import anthropic, fence, gemini, self_hosted

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (ROOT / "src", *sorted(ROOT.glob("addons/*/src")))
PACKAGES = tuple(sorted(path.parent.name for src in SOURCES for path in src.glob("*/__init__.py")))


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
    assert {"briefing_agent", "giveaway_agent", "home_llm", "home_platform"} <= set(PACKAGES)
    assert {model.__module__.split(".")[0] for model in found} == set(PACKAGES)
    assert {
        fence.Untrusted,
        anthropic.Reply,
        gemini.Reply,
        self_hosted.Reply,
        graph.Message,
    } <= set(found)


def test_every_model_states_extra() -> None:
    assert sorted(named(model) for model in models() if not stated(model)) == []


def test_extra_is_only_ever_forbid_or_ignore() -> None:
    assert {model.model_config.get("extra") for model in models()} <= {"forbid", "ignore"}


@pytest.mark.parametrize(
    "envelope",
    [anthropic.Envelope, gemini.Envelope, self_hosted.Envelope, graph.Reply, auth.Reply],
)
def test_an_envelope_we_do_not_own_ignores_unknown_fields(envelope: type[BaseModel]) -> None:
    assert envelope.model_config.get("extra") == "ignore"
