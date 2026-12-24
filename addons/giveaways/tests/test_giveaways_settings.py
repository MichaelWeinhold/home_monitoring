from pathlib import Path

from giveaway_agent.settings import settings

EXAMPLE = Path(__file__).resolve().parents[1] / "config.example.toml"


def test_the_add_on_s_example_holds_a_valid_giveaways_table() -> None:
    table = settings(EXAMPLE)

    assert table.mailbox == "you@outlook.com"
    assert table.model == "haiku"
