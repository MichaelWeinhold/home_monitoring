import pytest
from pydantic import BaseModel

from home_llm import anthropic, gemini, self_hosted


@pytest.mark.parametrize("envelope", [anthropic.Envelope, gemini.Envelope, self_hosted.Envelope])
def test_an_envelope_we_do_not_own_ignores_unknown_fields(envelope: type[BaseModel]) -> None:
    assert envelope.model_config.get("extra") == "ignore"
