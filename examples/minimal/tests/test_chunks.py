import pytest
from chunks import chunked


def test_even_split():
    assert list(chunked("abcdef", 2)) == [("a", "b"), ("c", "d"), ("e", "f")]


def test_last_chunk_is_shorter():
    assert list(chunked(range(5), 2)) == [(0, 1), (2, 3), (4,)]


def test_empty_input():
    assert list(chunked([], 3)) == []


def test_rejects_zero_size():
    with pytest.raises(ValueError, match="at least 1"):
        list(chunked("abc", 0))
