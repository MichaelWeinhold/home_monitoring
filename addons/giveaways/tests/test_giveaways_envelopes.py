import pytest
from pydantic import BaseModel

from giveaway_agent import auth, graph


@pytest.mark.parametrize("envelope", [graph.Reply, auth.Reply])
def test_an_envelope_we_do_not_own_ignores_unknown_fields(envelope: type[BaseModel]) -> None:
    assert envelope.model_config.get("extra") == "ignore"
