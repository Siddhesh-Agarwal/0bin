import importlib.metadata

import zerobin
from zerobin import routes


def test_package_version_matches_installed_metadata() -> None:
    assert importlib.metadata.version("zerobin") == zerobin.__version__


def test_routes_import_on_modern_python() -> None:
    """Importing the web app must not rely on removed stdlib modules (distutils)."""
    assert routes.app is not None
