import sys

from mylib import get_feature


def test_feature():
    result = get_feature()
    if sys.version_info >= (3, 13):
        assert result == "new_feature"
    else:
        assert result == "legacy_feature"


def test_python_version():
    """Verify we're running on a supported version."""
    assert sys.version_info >= (3, 11)
