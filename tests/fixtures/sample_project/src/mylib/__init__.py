import sys


def get_feature():
    if sys.version_info >= (3, 13):
        return "new_feature"
    return "legacy_feature"
