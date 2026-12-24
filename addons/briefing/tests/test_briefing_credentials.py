from briefing_agent.config import CREDENTIALS, UNIT, Secrets
from home_platform.addons import known


def test_the_loader_asks_for_exactly_what_the_agent_unit_declares() -> None:
    assert sorted(CREDENTIALS) == sorted(
        credential.name for credential in known().by_name[UNIT].credentials
    )


def test_every_agent_credential_is_a_field_of_its_secrets() -> None:
    assert {name.replace("-", "_") for name in CREDENTIALS} <= Secrets.model_fields.keys()
