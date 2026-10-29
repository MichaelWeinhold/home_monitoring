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
