import shutil

import pytest

pytest_plugins = ["pytester"]

collect_ignore_glob = ["fixtures/*"]


def pytest_collection_modifyitems(config, items):
    """Skip integration tests when prerequisites are missing."""
    skip_integration = pytest.mark.skip(
        reason="uv not found or integration not requested"
    )
    for item in items:
        if "integration" in item.keywords:
            if not shutil.which("uv"):
                item.add_marker(skip_integration)
