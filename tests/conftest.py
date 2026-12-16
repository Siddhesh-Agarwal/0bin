"""Shared pytest fixtures.

The config directory (which holds the secret key and therefore the derived
admin URL) is created once for the whole test session: routes register the
admin URL at import time, so it must not change between tests. The data
directory is isolated per test.
"""

import atexit
import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

_SESSION_ROOT = Path(tempfile.mkdtemp(prefix="zerobin-tests-"))
atexit.register(shutil.rmtree, _SESSION_ROOT, ignore_errors=True)

os.environ["ZEROBIN_DATA_DIR"] = str(_SESSION_ROOT / "data")
os.environ["ZEROBIN_CONFIG_DIR"] = str(_SESSION_ROOT / "config")

import pytest  # noqa: E402

from zerobin import utils  # noqa: E402
from zerobin.paste import Paste  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """Reset the settings singleton, keep the config dir, isolate paste data."""
    utils.SettingsContainer._instance = None
    Paste.DIR_CACHE.clear()
    monkeypatch.setenv("ZEROBIN_DATA_DIR", str(tmp_path / "data"))
    utils.ensure_app_context()
    yield
    Paste.DIR_CACHE.clear()
    utils.SettingsContainer._instance = None
