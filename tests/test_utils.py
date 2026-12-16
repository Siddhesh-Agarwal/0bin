from pathlib import Path

import pytest

from zerobin.utils import (
    check_csrf,
    check_password,
    ensure_app_context,
    get_csrf_token,
    hash_password,
    settings,
    strtobool,
)


@pytest.mark.parametrize(
    "value",
    ["y", "yes", "t", "true", "on", "1", " TRUE ", True],
)
def test_strtobool_truthy(value: object) -> None:
    assert strtobool(value) is True


@pytest.mark.parametrize(
    "value",
    ["n", "no", "f", "false", "off", "0", " FALSE ", False],
)
def test_strtobool_falsy(value: object) -> None:
    assert strtobool(value) is False


def test_strtobool_rejects_junk() -> None:
    with pytest.raises(ValueError):
        strtobool("maybe")


def test_password_round_trip() -> None:
    settings.ADMIN_PASSWORD_FILE.write_bytes(hash_password("s3cret"))

    assert check_password("s3cret") is True
    assert check_password("wrong") is False


def test_ensure_app_context_creates_admin_password_placeholder(
    tmp_path: Path,
) -> None:
    config_dir = tmp_path / "fresh-config"
    data_dir = tmp_path / "fresh-data"

    ensure_app_context(data_dir=data_dir, config_dir=config_dir)

    assert (config_dir / "secret_key").is_file()
    assert (config_dir / "admin_password").is_file()


def test_ensure_app_context_is_idempotent_for_secret_key() -> None:
    first = settings.SECRET_KEY
    ensure_app_context(data_dir=settings.DATA_DIR, config_dir=settings.CONFIG_DIR)

    assert settings.SECRET_KEY == first


def test_csrf_helpers_round_trip() -> None:
    session = {}

    token = get_csrf_token(session)

    assert token
    assert get_csrf_token(session) == token
    assert check_csrf(session, token) is True
    assert check_csrf(session, "nope") is False
    assert check_csrf({}, token) is False
    assert check_csrf(session, None) is False


class _DictSession(dict[str, object]):
    def save(self) -> None:
        self.saved = True


def test_csrf_token_saves_session_when_save_is_available() -> None:
    session = _DictSession()

    get_csrf_token(session)

    assert session.saved is True
