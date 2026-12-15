import importlib.metadata

import zerobin


def test_package_version_matches_installed_metadata():
    assert importlib.metadata.version("zerobin") == zerobin.__version__


def test_routes_import_on_modern_python():
    """Importing the web app must not rely on removed stdlib modules (distutils)."""
    import zerobin.routes  # noqa: F401


def test_bottle_dependency_is_capped_to_013_line():
    requirements = importlib.metadata.requires("zerobin") or []
    assert any(
        req.startswith("bottle") and "<0.14" in req for req in requirements
    )
