import sys

import gated

NEW = sys.version_info >= (3, 13)


def test_flavour():
    assert gated.flavour() == ("new" if NEW else "old")


def test_step():
    assert gated.step(1) == (2 if NEW else 0)
