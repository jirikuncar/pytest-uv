"""Split an iterable into fixed-size chunks."""

import sys
from collections.abc import Iterable, Iterator
from itertools import islice
from typing import TypeVar

__all__ = ["chunked"]

T = TypeVar("T")


def chunked(items: Iterable[T], size: int) -> Iterator[tuple[T, ...]]:
    """Yield tuples of ``size`` items; the last one may be shorter."""
    if size < 1:
        raise ValueError("size must be at least 1")
    if sys.version_info >= (3, 12):
        from itertools import batched

        yield from batched(items, size)
        return
    iterator = iter(items)
    while chunk := tuple(islice(iterator, size)):
        yield chunk
