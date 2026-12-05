"""Convert integers to Roman numerals and back."""

__all__ = ["from_roman", "to_roman"]

_NUMERALS = (
    (1000, "M"),
    (900, "CM"),
    (500, "D"),
    (400, "CD"),
    (100, "C"),
    (90, "XC"),
    (50, "L"),
    (40, "XL"),
    (10, "X"),
    (9, "IX"),
    (5, "V"),
    (4, "IV"),
    (1, "I"),
)


def to_roman(number: int) -> str:
    """Return ``number`` (1 to 3999) as a Roman numeral: ``to_roman(14) == "XIV"``."""
    if not 0 < number < 4000:
        raise ValueError(f"{number} is outside 1..3999")
    digits = []
    for value, numeral in _NUMERALS:
        count, number = divmod(number, value)
        digits.append(numeral * count)
    return "".join(digits)


def from_roman(numeral: str) -> int:
    """Return the integer a Roman numeral stands for: ``from_roman("XIV") == 14``."""
    total = 0
    rest = numeral
    for value, symbol in _NUMERALS:
        while rest.startswith(symbol):
            total += value
            rest = rest.removeprefix(symbol)
    if rest or not numeral or to_roman(total) != numeral:
        raise ValueError(f"{numeral!r} is not a valid Roman numeral")
    return total
