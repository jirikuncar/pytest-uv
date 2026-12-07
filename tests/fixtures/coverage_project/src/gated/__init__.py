import sys

if sys.version_info >= (3, 13):

    def flavour():
        return "new"

else:

    def flavour():
        return "old"


def step(x):
    if sys.version_info >= (3, 13):
        return x + 1
    return x - 1
