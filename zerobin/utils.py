import hashlib
import hmac
import os
import secrets
from collections.abc import Mapping, MutableMapping
from pathlib import Path
from runpy import run_path
from types import ModuleType
from typing import Any, ClassVar, Self

from platformdirs import user_config_dir, user_data_dir

import zerobin
from zerobin import default_settings


class SettingsValidationError(Exception):
    pass


def strtobool(value: object) -> bool:
    """Convert a human readable truth value to ``True``/``False``.

    Drop-in replacement for the :func:`distutils.util.strtobool` helper that
    was removed from the standard library in Python 3.12.
    """
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    if normalized in ("y", "yes", "t", "true", "on", "1"):
        return True
    if normalized in ("n", "no", "f", "false", "off", "0"):
        return False
    raise ValueError(f"invalid truth value {value!r}")


class SettingsContainer:
    """
        Singleton containing the settings for the whole app
    """

    _instance: ClassVar[Self | None] = None

    def __new__(cls, *args: object, **kwargs: object) -> Self:

        if not cls._instance:
            cls._instance = super().__new__(cls, *args, **kwargs)
            cls._instance.update_with_module(default_settings)
        return cls._instance

    def update_with_dict(self, mapping: Mapping[str, Any]) -> Self:
        """
            Update settings with values from the given mapping object.
            (Taking only variable with uppercased name)
        """
        for name, value in mapping.items():
            if name.isupper():
                setattr(self, name, value)
        return self

    def update_with_module(self, module: ModuleType) -> Self:
        """
            Update settings with values from the given module.
            Uses update_with_dict() behind the scenes.
        """
        return self.update_with_dict(module.__dict__)

    @classmethod
    def from_module(cls, module: ModuleType) -> Self:
        """
            Create an instance of SettingsContainer with values based
            on the one in the passed module.
        """
        params = cls()
        params.update_with_module(module)
        return params

    def update_with_file(self, filepath: str | os.PathLike[str]) -> Self:
        """
            Update settings with values from the given module file.
            Uses update_with_dict() behind the scenes.
        """
        params = run_path(str(filepath))
        return self.update_with_dict(params)


settings = SettingsContainer()


def ensure_app_context(
    data_dir: str | os.PathLike[str] | None = None,
    config_dir: str | os.PathLike[str] | None = None,
) -> None:
    """ Ensure all the variable things we generate are available.

        This will make sure we have:

        - a var dir
        - a content dir
        - a secret key
        - an admin URL

        This function is idempotent if nothing touch the files it created.
    """

    app_dirs_name = "0bin"
    app_dirs_author = "Siddhesh-Agarwal"

    data_dir = data_dir or os.environ.get("ZEROBIN_DATA_DIR")
    config_dir = config_dir or os.environ.get("ZEROBIN_CONFIG_DIR")

    settings.DATA_DIR = Path(
        data_dir or user_data_dir(app_dirs_name, app_dirs_author)
    ).expanduser()
    settings.DATA_DIR.mkdir(exist_ok=True, parents=True)

    settings.CONFIG_DIR = Path(
        config_dir or user_config_dir(app_dirs_name, app_dirs_author)
    ).expanduser()
    settings.CONFIG_DIR.mkdir(exist_ok=True, parents=True)

    settings.STATIC_FILES_ROOT = zerobin.ROOT_DIR / "static"

    settings.PASTE_FILES_ROOT = settings.DATA_DIR / "pastes"
    settings.PASTE_FILES_ROOT.mkdir(exist_ok=True)

    settings.SESSIONS_DIR = settings.DATA_DIR / "sessions"
    settings.SESSIONS_DIR.mkdir(exist_ok=True)

    custom_views_dir = settings.CONFIG_DIR / "custom_views"
    custom_views_dir.mkdir(exist_ok=True)
    settings.CUSTOM_VIEWS_DIR = custom_views_dir

    secret_key_file = settings.CONFIG_DIR / "secret_key"
    if not secret_key_file.is_file():
        secret_key_file.write_text(secrets.token_urlsafe(64))
    settings.SECRET_KEY = secret_key_file.read_text()

    admin_password_file = settings.CONFIG_DIR / "admin_password"
    if not admin_password_file.is_file():
        admin_password_file.write_text(
            "No password set. Use the set_admin_password command. Don't write this file by hand."
        )
    settings.ADMIN_PASSWORD_FILE = admin_password_file

    payload = ("admin" + settings.SECRET_KEY).encode("ascii")
    settings.ADMIN_URL = "/admin/" + hashlib.sha256(payload).hexdigest() + "/"

    settings_file = settings.CONFIG_DIR / "settings.py"
    if not settings_file.is_file():
        default_config = (zerobin.ROOT_DIR / "default_settings.py").read_text()
        settings_file.write_text(default_config)

    settings.update_with_file(settings_file)


def hash_password(password: str) -> bytes:
    return hashlib.scrypt(
        password.encode("utf8"),
        salt=settings.SECRET_KEY.encode("ascii"),
        n=16384,
        r=8,
        p=1,
        dklen=32,
    )


def check_password(password: str) -> bool:
    try:
        return hmac.compare_digest(
            settings.ADMIN_PASSWORD_FILE.read_bytes(), hash_password(password)
        )
    except (FileNotFoundError, AttributeError):
        return False


def get_csrf_token(session: MutableMapping[str, Any]) -> str:
    """Return the session CSRF token, creating and persisting it if needed."""
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
        save = getattr(session, "save", None)
        if callable(save):
            save()
    return str(token)


def check_csrf(session: Mapping[str, Any] | None, token: object) -> bool:
    """Constant-time check that ``token`` matches the token bound to ``session``."""
    if not session or not token:
        return False
    expected = session.get("csrf_token")
    if not expected:
        return False
    return hmac.compare_digest(str(expected), str(token))

