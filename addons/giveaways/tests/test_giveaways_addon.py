from giveaway_agent.addon import ADDON
from home_platform.addons import distributions, installed


def test_the_giveaway_library_is_installed_and_runs_no_unit() -> None:
    assert installed()["giveaways"] == ADDON
    assert ADDON.units == ()


def test_the_giveaway_library_ships_in_its_own_distribution() -> None:
    assert distributions()["giveaways"] == "home-giveaways"
