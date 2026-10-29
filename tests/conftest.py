from pathlib import Path

import pytest

from home_platform import capabilities
from home_platform.capabilities import Capability

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def example_config_path() -> Path:
    return REPO_ROOT / "config.example.toml"


@pytest.fixture(autouse=True)
def host(monkeypatch: pytest.MonkeyPatch) -> dict[Capability, str | None]:
    answers: dict[Capability, str | None] = dict.fromkeys(Capability)
    monkeypatch.setattr(capabilities, "ANSWERS", answers)
    return answers
