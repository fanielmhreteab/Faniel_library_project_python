"""ISBN parsing and checksum verification (ISBN-10 and ISBN-13).

A plain length check accepts typing mistakes such as swapped digits.
The check digit defined in ISO 2108 catches every single-digit error
and almost every transposition, so it is verified here.

Only ASCII digits are accepted: ``str.isdigit`` would also accept
characters such as ``'²'`` or Arabic-Indic digits, which are not valid.
"""

import re

from .exceptions import ValidationError

_ISBN10_PATTERN = re.compile(r"[0-9]{9}[0-9X]")
_ISBN13_PATTERN = re.compile(r"[0-9]{13}")


def normalise(raw):
    """Remove spaces and hyphens and upper-case a trailing ``x``."""
    return re.sub(r"[\s-]", "", raw or "").upper()


def is_valid_isbn10(code):
    """Return True if ``code`` is a 10-character ISBN with a good check."""
    if not _ISBN10_PATTERN.fullmatch(code):
        return False
    # Weights 10..1; the letter X stands for the value 10.
    values = [10 if ch == "X" else int(ch) for ch in code]
    total = sum(weight * value
                for weight, value in zip(range(10, 0, -1), values))
    return total % 11 == 0 and "X" not in code[:9]


def check_digit13(first_twelve):
    """Return the ISBN-13 check digit for the first 12 digits."""
    total = sum(int(ch) * (3 if index % 2 else 1)
                for index, ch in enumerate(first_twelve))
    return str((10 - total % 10) % 10)


def is_valid_isbn13(code):
    """Return True if ``code`` is a 13-digit ISBN with a good check."""
    if not _ISBN13_PATTERN.fullmatch(code):
        return False
    return code[-1] == check_digit13(code[:12])


def to_isbn13(code):
    """Convert a valid ISBN-10 to ISBN-13 (13-digit codes pass through)."""
    if len(code) == 13:
        return code
    stem = "978" + code[:9]
    return stem + check_digit13(stem)


def validate_isbn(raw):
    """Return the cleaned ISBN or raise ValidationError explaining why."""
    code = normalise(raw)
    if not code:
        raise ValidationError("ISBN cannot be empty.")
    if len(code) not in (10, 13):
        raise ValidationError(
            "ISBN must have 10 or 13 characters (hyphens are allowed).")
    valid = is_valid_isbn10(code) if len(code) == 10 \
        else is_valid_isbn13(code)
    if not valid:
        raise ValidationError(
            "ISBN check digit is wrong - please re-check the number.")
    return code


def canonical_key(code):
    """Return the ISBN-13 form used to detect duplicates across formats."""
    return to_isbn13(normalise(code))
