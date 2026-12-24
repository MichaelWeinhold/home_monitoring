import re
from datetime import time
from pathlib import Path

import pytest

from home_platform.config_file import (
    CORE,
    CORE_TABLES,
    BrokerTable,
    ChannelName,
    ConfigFileError,
    NotifierTable,
    ownership,
    section,
)

CHOSEN = b"[notifier]\nchannels = ['telegram']\n\n[notifier.telegram]\n"
TWICE = b"[notifier]\nchannels = ['telegram', 'telegram']\n\n[notifier.telegram]\n"


def written(tmp_path: Path, body: bytes) -> Path:
    path = tmp_path / "config.toml"
    path.write_bytes(body)
    return path


def test_a_missing_table_takes_the_defaults(tmp_path: Path) -> None:
    assert section(written(tmp_path, b""), "broker", BrokerTable) == BrokerTable()


def test_a_table_is_read(tmp_path: Path) -> None:
    path = written(tmp_path, CHOSEN + b"chat_id = 42\n")
    table = section(path, "notifier", NotifierTable)
    assert table.channels == (ChannelName.TELEGRAM,)
    assert table.telegram is not None
    assert table.telegram.chat_id == 42


def test_a_byte_order_mark_is_accepted(tmp_path: Path) -> None:
    path = written(tmp_path, b"\xef\xbb\xbf[broker]\nhost = 'pi.local'\n")
    assert section(path, "broker", BrokerTable).host == "pi.local"


def test_a_missing_file_says_how_to_make_one(tmp_path: Path) -> None:
    with pytest.raises(ConfigFileError, match=r"copy config\.example\.toml"):
        section(tmp_path / "config.toml", "broker", BrokerTable)


@pytest.mark.parametrize(
    ("content", "complaint"),
    [
        pytest.param(b"[broker\n", "not valid TOML", id="invalid toml"),
        pytest.param(b"host = '\xff'\n", "not UTF-8", id="text that is not utf-8"),
        pytest.param(b"broker = 'pi.local'\n", "not a table", id="a value where a table belongs"),
    ],
)
def test_a_file_that_is_not_a_table_of_toml_is_refused(
    tmp_path: Path, content: bytes, complaint: str
) -> None:
    with pytest.raises(ConfigFileError, match=complaint):
        section(written(tmp_path, content), "broker", BrokerTable)


def test_a_secret_put_in_a_table_is_refused_without_being_printed(tmp_path: Path) -> None:
    path = written(
        tmp_path,
        CHOSEN + b"chat_id = 42\nbot_token = 'hunter2'\n",
    )
    with pytest.raises(ConfigFileError, match="bot_token") as refused:
        section(path, "notifier", NotifierTable)
    assert "hunter2" not in str(refused.value)


def test_a_missing_chat_id_is_refused_without_echoing_the_table(tmp_path: Path) -> None:
    path = written(tmp_path, CHOSEN + b"note = 'hunter2'\n")
    with pytest.raises(ConfigFileError, match="chat_id") as refused:
        section(path, "notifier", NotifierTable)
    assert "hunter2" not in str(refused.value)
    assert "input_value" not in str(refused.value)


@pytest.mark.parametrize(
    ("content", "complaint"),
    [
        pytest.param(b"[notifier]\n", "channels: Field required", id="no channels"),
        pytest.param(b"[notifier]\nchannels = []\n", "at least 1 item", id="no channel"),
        pytest.param(
            TWICE + b"chat_id = 1\n",
            "channels names telegram more than once",
            id="a channel twice",
        ),
        pytest.param(b"[notifier]\nchannels = ['pigeon']\n", "'telegram'", id="an unknown channel"),
        pytest.param(
            b"[notifier]\nchannels = ['telegram']\n",
            "channels chooses telegram without [notifier.telegram]",
            id="a chosen channel without its table",
        ),
    ],
)
def test_a_choice_of_channels_nobody_could_deliver_through_is_refused(
    tmp_path: Path, content: bytes, complaint: str
) -> None:
    with pytest.raises(ConfigFileError, match=re.escape(complaint)) as refused:
        section(written(tmp_path, content), "notifier", NotifierTable)
    assert "input_value" not in str(refused.value)


def test_a_refused_choice_never_echoes_the_rest_of_the_table(tmp_path: Path) -> None:
    path = written(
        tmp_path,
        TWICE + b"chat_id = 987654321\n",
    )
    with pytest.raises(ConfigFileError) as refused:
        section(path, "notifier", NotifierTable)
    assert "987654321" not in str(refused.value)


def test_the_example_config_has_an_owner_for_every_table(example_config_path: Path) -> None:
    owned = ownership(example_config_path)

    assert owned.core.addons.enabled == ("briefing", "giveaways")
    assert {name for name, owner in owned.owners.items() if owner == CORE} == CORE_TABLES
    assert owned.owners["giveaways"] == "giveaways"
    assert owned.owners["briefing"] == "briefing"
    assert set(owned.owners) == {*CORE_TABLES, "briefing", "giveaways"}


def test_a_file_with_core_tables_alone_needs_no_addon(tmp_path: Path) -> None:
    owned = ownership(written(tmp_path, b"[broker]\nhost = 'pi.local'\n"))

    assert owned.core.addons.enabled == ()
    assert owned.core.broker.host == "pi.local"
    assert owned.owners == {"broker": CORE}


def test_core_owns_the_awake_times_with_no_addon_enabled(tmp_path: Path) -> None:
    owned = ownership(written(tmp_path, b"[sleep]\nawake_at = ['06:45', '18:00']\n"))

    assert owned.core.sleep.awake_at == (time(6, 45), time(18, 0))
    assert owned.owners == {"sleep": CORE}


def test_a_file_without_a_sleep_table_keeps_no_awake_time(tmp_path: Path) -> None:
    assert ownership(written(tmp_path, b"[broker]\n")).core.sleep.awake_at == ()


@pytest.mark.parametrize(
    ("content", "complaint"),
    [
        pytest.param(b"[brokr]\nhost = 'pi.local'\n", "[brokr] —", id="a typo"),
        pytest.param(
            b"[giveaways]\nmailbox = 'a@b.c'\n", "[giveaways] —", id="an add-on not enabled"
        ),
        pytest.param(
            b"[addons]\nenabled = ['giveaways']\n\n[weather]\nlatitude = 1.0\n",
            "[weather] —",
            id="a table an add-on kept at the top level before it moved",
        ),
        pytest.param(b"stray = 1\n", "[stray] —", id="a top-level key"),
    ],
)
def test_a_table_nobody_owns_is_refused(tmp_path: Path, content: bytes, complaint: str) -> None:
    with pytest.raises(ConfigFileError, match=re.escape(complaint)) as refused:
        ownership(written(tmp_path, content))
    assert "[addons] enabled names it" in str(refused.value)


@pytest.mark.parametrize(
    ("content", "complaint"),
    [
        pytest.param(b"[addons]\nenabeld = []\n", "addons.enabeld", id="an extra key"),
        pytest.param(
            b"[addons]\nenabled = ['Briefing']\n", "addons.enabled.0", id="a malformed name"
        ),
        pytest.param(
            b"[addons]\nenabled = ['briefing', 'briefing']\n",
            "enabled names briefing more than once",
            id="a name twice",
        ),
        pytest.param(b"[broker]\nport = 0\n", "broker.port", id="an invalid core table"),
        pytest.param(b"[sleep]\nawake_at = ['hunter2']\n", "sleep.awake_at.0", id="an awake time"),
        pytest.param(
            b"[sleep]\nawake_at = ['06:45', '06:45']\n",
            "awake_at names a time more than once",
            id="an awake time twice",
        ),
        pytest.param(
            b"[notifier]\nchannels = ['telegram']\nsecret = 'hunter2'\n",
            "notifier",
            id="a notifier without its channel table",
        ),
    ],
)
def test_an_invalid_core_table_is_refused_without_echoing_it(
    tmp_path: Path, content: bytes, complaint: str
) -> None:
    with pytest.raises(ConfigFileError, match=re.escape(complaint)) as refused:
        ownership(written(tmp_path, content))
    assert "hunter2" not in str(refused.value)
    assert "input_value" not in str(refused.value)
