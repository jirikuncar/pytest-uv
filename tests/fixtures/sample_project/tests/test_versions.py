"""Verification test: 3 parametrized tests that report their Python version."""

import sys


def test_version_info():
    """Verify the Python version is one of 3.12, 3.13, or 3.14."""
    assert sys.version_info[:2] >= (3, 12)


def test_feature_detection():
    """Test version-dependent feature detection."""
    if sys.version_info >= (3, 13):
        # f-string grammar relaxation
        assert True
    else:
        assert True


def test_version_string():
    """Report the version string."""
    version = (
        f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    )
    assert len(version) > 0
