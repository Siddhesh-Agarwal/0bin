"""Shared pytest fixtures.

Environment variables are set before importing ``zerobin`` so that the
module-level ``ensure_app_context()`` call in :mod:`zerobin.routes` never
touches the developer's real data directory.
"""

import os
import tempfile
from pathlib import Path

_TMP_ROOT = Path(tempfile.mkdtemp(prefix="zerobin-tests-"))

os.environ.setdefault("ZEROBIN_DATA_DIR", str(_TMP_ROOT / "data"))
os.environ.setdefault("ZEROBIN_CONFIG_DIR", str(_TMP_ROOT / "config"))

import pytest  # noqa: E402

from zerobin import utils  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_settings(tmp_path, monkeypatch):
    """Give every test a clean settings singleton and throwaway directories."""
    from zerobin.paste import Paste

    utils.SettingsContainer._instance = None
    Paste.DIR_CACHE.clear()
    monkeypatch.setenv("ZEROBIN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ZEROBIN_CONFIG_DIR", str(tmp_path / "config"))
    utils.ensure_app_context()
    yield
    Paste.DIR_CACHE.clear()
    utils.SettingsContainer._instance = None
