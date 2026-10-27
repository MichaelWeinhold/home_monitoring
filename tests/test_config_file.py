from pathlib import Path

import pytest

from home_platform.config_file import BrokerTable, ConfigFileError, NotifierTable, section


def written(tmp_path: Path, body: bytes) -> Path:
    path = tmp_path / "config.toml"
    path.write_bytes(body)
    return path


def test_a_missing_table_takes_the_defaults(tmp_path: Path) -> None:
    assert section(written(tmp_path, b""), "broker", BrokerTable) == BrokerTable()


def test_a_table_is_read(tmp_path: Path) -> None:
    path = written(tmp_path, b"[notifier]\nchat_id = 42\n")
    assert section(path, "notifier", NotifierTable).chat_id == 42


def test_a_byte_order_mark_is_accepted(tmp_path: Path) -> None:
    path = written(tmp_path, b"\xef\xbb\xbf[broker]\nhost = 'pi.local'\n")
    assert section(path, "broker", BrokerTable).host == "pi.local"


def test_a_missing_file_says_how_to_make_one(tmp_path: Path) -> None:
    with pytest.raises(ConfigFileError, match=r"copy config\.example\.toml"):
        section(tmp_path / "config.toml", "broker", BrokerTable)


def test_invalid_toml_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigFileError, match="not valid TOML"):
        section(written(tmp_path, b"[broker\n"), "broker", BrokerTable)


def test_text_that_is_not_utf8_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigFileError, match="not UTF-8"):
        section(written(tmp_path, b"host = '\xff'\n"), "broker", BrokerTable)


def test_a_value_where_a_table_belongs_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigFileError, match="not a table"):
        section(written(tmp_path, b"broker = 'pi.local'\n"), "broker", BrokerTable)


def test_a_secret_put_in_a_table_is_refused_without_being_printed(tmp_path: Path) -> None:
    path = written(tmp_path, b"[notifier]\nchat_id = 42\nbot_token = 'hunter2'\n")
    with pytest.raises(ConfigFileError, match="bot_token") as refused:
        section(path, "notifier", NotifierTable)
    assert "hunter2" not in str(refused.value)


def test_a_missing_chat_id_is_refused_without_echoing_the_table(tmp_path: Path) -> None:
    path = written(tmp_path, b"[notifier]\nnote = 'hunter2'\n")
    with pytest.raises(ConfigFileError, match="chat_id") as refused:
        section(path, "notifier", NotifierTable)
    assert "hunter2" not in str(refused.value)
    assert "input_value" not in str(refused.value)
