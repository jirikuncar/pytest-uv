import pytest
from hypothesis import given
from hypothesis import strategies as st
from roman import from_roman, to_roman


@pytest.mark.parametrize(
    ("number", "numeral"),
    [(1, "I"), (4, "IV"), (14, "XIV"), (1994, "MCMXCIV"), (3999, "MMMCMXCIX")],
)
def test_known_values(number, numeral):
    assert to_roman(number) == numeral
    assert from_roman(numeral) == number


@given(st.integers(min_value=1, max_value=3999))
def test_round_trip(number):
    assert from_roman(to_roman(number)) == number


@pytest.mark.parametrize("numeral", ["", "IIII", "IC", "ABC"])
def test_rejects_invalid(numeral):
    with pytest.raises(ValueError, match="not a valid Roman numeral"):
        from_roman(numeral)
