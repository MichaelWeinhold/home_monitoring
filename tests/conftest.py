from pathlib import Path

import pytest

from home_platform import capabilities
from home_platform.capabilities import Capability

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = "config.example.toml"


def composed_example() -> str:
    parts = (REPO_ROOT / EXAMPLE, *sorted(REPO_ROOT.glob(f"addons/*/{EXAMPLE}")))
    return "\n".join(path.read_text(encoding="utf-8") for path in parts)


@pytest.fixture
def example_config_path(tmp_path: Path) -> Path:
    path = tmp_path / EXAMPLE
    path.write_text(composed_example(), encoding="utf-8")
    return path


@pytest.fixture(autouse=True)
def host(monkeypatch: pytest.MonkeyPatch) -> dict[Capability, str | None]:
    answers: dict[Capability, str | None] = dict.fromkeys(Capability)
    monkeypatch.setattr(capabilities, "ANSWERS", answers)
    return answers
