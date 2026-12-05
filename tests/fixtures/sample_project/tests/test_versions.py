"""Checks that run on every worker: version, isolation and plugin wiring."""

import sys
from pathlib import Path

import pytest


def test_version_info():
    assert sys.version_info[:2] >= (3, 11)


def test_python_version_fixture(python_version):
    assert python_version == f"{sys.version_info.major}.{sys.version_info.minor}"


@pytest.mark.parametrize("module", ["pytest", "_pytest", "pluggy", "xdist"])
def test_third_party_from_worker_venv(module):
    imported = __import__(module)
    assert (
        Path(imported.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
    ), f"{module} imported from {imported.__file__}, outside {sys.prefix}"


def test_no_foreign_site_packages():
    prefix = Path(sys.prefix).resolve()
    foreign = [
        p
        for p in sys.path
        if "site-packages" in p and not Path(p).resolve().is_relative_to(prefix)
    ]
    assert not foreign


def test_project_package_importable():
    import mylib

    assert mylib.get_feature()
