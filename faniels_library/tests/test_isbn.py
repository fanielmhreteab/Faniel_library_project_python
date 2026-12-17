"""Tests for ISBN checksum verification."""

import unittest

from helpers import VALID_ISBN10, VALID_ISBN13, make_isbn

from faniels_library import isbn
from faniels_library.exceptions import ValidationError


class TestChecksums(unittest.TestCase):
    """is_valid_isbn10 / is_valid_isbn13 on good and bad codes."""

    def test_valid_isbn13(self):
        """A correct ISBN-13 passes."""
        self.assertTrue(isbn.is_valid_isbn13(VALID_ISBN13))

    def test_valid_isbn10(self):
        """A correct ISBN-10 passes."""
        self.assertTrue(isbn.is_valid_isbn10(VALID_ISBN10))

    def test_isbn10_with_x_check_digit(self):
        """ISBN-10 codes ending in X (value 10) are valid."""
        self.assertTrue(isbn.is_valid_isbn10("080442957X"))

    def test_x_only_allowed_as_last_isbn10_character(self):
        """An X inside the number is rejected."""
        self.assertFalse(isbn.is_valid_isbn10("08044X9572"))

    def test_single_wrong_digit_detected(self):
        """Changing any single digit breaks the ISBN-13 checksum."""
        for position in range(13):
            digits = list(VALID_ISBN13)
            digits[position] = str((int(digits[position]) + 1) % 10)
            self.assertFalse(isbn.is_valid_isbn13("".join(digits)),
                             f"position {position}")

    def test_transposed_digits_detected(self):
        """Swapping two neighbouring different digits is caught."""
        swapped = "9780132350848"          # last two digits swapped
        self.assertFalse(isbn.is_valid_isbn13(swapped))

    def test_wrong_lengths_rejected(self):
        """Codes that are not 10 or 13 characters are invalid."""
        for code in ("", "123", "97801323508", "978013235088400"):
            self.assertFalse(isbn.is_valid_isbn13(code))
            self.assertFalse(isbn.is_valid_isbn10(code))

    def test_non_ascii_digits_rejected(self):
        """Look-alike digits (Arabic-Indic, superscripts) are refused."""
        self.assertFalse(isbn.is_valid_isbn13("97801323508٨٤"))
        self.assertFalse(isbn.is_valid_isbn13("978013235088²"))

    def test_letters_rejected(self):
        """Letters are never valid in an ISBN-13."""
        self.assertFalse(isbn.is_valid_isbn13("978013235088A"))


class TestNormaliseAndConvert(unittest.TestCase):
    """Cleaning user input and converting between formats."""

    def test_normalise_strips_hyphens_and_spaces(self):
        """Typical hand-typed formats are cleaned."""
        self.assertEqual(isbn.normalise(" 978-0-13-235088-4 "),
                         VALID_ISBN13)

    def test_normalise_uppercases_x(self):
        """A lower-case x becomes X."""
        self.assertEqual(isbn.normalise("0-8044-2957-x"), "080442957X")

    def test_normalise_handles_none(self):
        """None is treated as an empty string."""
        self.assertEqual(isbn.normalise(None), "")

    def test_isbn10_converts_to_isbn13(self):
        """The ISBN-10 of Clean Code maps to its ISBN-13."""
        self.assertEqual(isbn.to_isbn13(VALID_ISBN10), VALID_ISBN13)

    def test_canonical_key_equal_for_both_formats(self):
        """Both formats of the same book give one duplicate key."""
        self.assertEqual(isbn.canonical_key("0-13-235088-2"),
                         isbn.canonical_key("978-0-13-235088-4"))

    def test_generated_isbns_are_valid(self):
        """The test helper really produces valid numbers."""
        for number in (0, 1, 99, 123456789):
            self.assertTrue(isbn.is_valid_isbn13(make_isbn(number)))


class TestValidateIsbn(unittest.TestCase):
    """validate_isbn returns a clean code or explains the problem."""

    def test_returns_cleaned_code(self):
        """Valid input comes back without hyphens."""
        self.assertEqual(isbn.validate_isbn("978-0-13-235088-4"),
                         VALID_ISBN13)

    def test_empty_and_none_rejected(self):
        """Empty input has its own message."""
        for value in ("", "   ", None):
            with self.assertRaisesRegex(ValidationError, "empty"):
                isbn.validate_isbn(value)

    def test_length_error_message(self):
        """Wrong length is reported as a length problem."""
        with self.assertRaisesRegex(ValidationError, "10 or 13"):
            isbn.validate_isbn("12345")

    def test_checksum_error_message(self):
        """Right length but wrong check digit mentions the check digit."""
        with self.assertRaisesRegex(ValidationError, "check digit"):
            isbn.validate_isbn("9780132350885")


if __name__ == "__main__":
    unittest.main()
