"""Tests for the shared input validators."""

import unittest

import helpers  # noqa: F401  (sets up sys.path)

from faniels_library import config, validators
from faniels_library.exceptions import ValidationError


class TestRequireText(unittest.TestCase):
    """require_text: trimming, limits and hostile characters."""

    def test_trims_and_collapses_whitespace(self):
        """Leading, trailing and repeated spaces are cleaned up."""
        self.assertEqual(validators.require_text("  Die   Welt \n", "T"),
                         "Die Welt")

    def test_rejects_none_empty_and_blank(self):
        """Nothing, an empty string and spaces are all 'empty'."""
        for value in (None, "", "   ", "\t\n"):
            with self.assertRaisesRegex(ValidationError, "empty"):
                validators.require_text(value, "Title")

    def test_rejects_non_text(self):
        """Numbers and lists are not accepted as text."""
        for value in (42, ["a"], 3.5):
            with self.assertRaisesRegex(ValidationError, "text"):
                validators.require_text(value, "Title")

    def test_length_limit_boundary(self):
        """Exactly the maximum is allowed; one more is refused."""
        limit = config.MAX_TEXT_LENGTH
        self.assertEqual(len(validators.require_text("x" * limit, "T")),
                         limit)
        with self.assertRaisesRegex(ValidationError, "too long"):
            validators.require_text("x" * (limit + 1), "T")

    def test_control_characters_rejected(self):
        """NUL, bell and zero-width/format characters are refused."""
        for bad in ("a\x00b", "a\x07b", "a​b"):
            with self.assertRaisesRegex(ValidationError, "invalid char"):
                validators.require_text(bad, "Name")

    def test_unicode_letters_allowed(self):
        """German umlauts, ß and other scripts are fine."""
        self.assertEqual(validators.require_text("Größe Ärger Ünal", "N"),
                         "Größe Ärger Ünal")


class TestEmail(unittest.TestCase):
    """validate_email accepts normal addresses and rejects malformed."""

    def test_valid_addresses_lowercased(self):
        """Valid e-mails are normalised to lower case."""
        self.assertEqual(validators.validate_email("Anna.M@Example.DE"),
                         "anna.m@example.de")
        self.assertEqual(validators.validate_email("a+b@mail.uni-bonn.de"),
                         "a+b@mail.uni-bonn.de")

    def test_invalid_addresses(self):
        """A range of malformed addresses is rejected."""
        bad = ["plain", "@example.de", "a@", "a@b", "a b@example.de",
               "a@@example.de", "a@example..de", ".a@example.de",
               "a.@example.de", "a..b@example.de", "a@example.d",
               "a@-.de x"]
        for value in bad:
            with self.assertRaises(ValidationError, msg=value):
                validators.validate_email(value)

    def test_overlong_local_part_rejected(self):
        """The local part may not exceed 64 characters."""
        with self.assertRaises(ValidationError):
            validators.validate_email("a" * 65 + "@example.de")


class TestPhone(unittest.TestCase):
    """validate_phone accepts German formats only within sane limits."""

    def test_accepts_common_formats(self):
        """International and local formats are accepted."""
        for value in ("+49 30 1234567", "030/1234567", "(030) 12 34 567",
                      "+49-89-2345678"):
            self.assertEqual(validators.validate_phone(value), value)

    def test_rejects_letters_and_too_short_or_long(self):
        """Letters, too few and too many digits are refused."""
        for value in ("call me", "12345", "1" * 16, "+49 (abc) 123456"):
            with self.assertRaises(ValidationError, msg=value):
                validators.validate_phone(value)


class TestCopies(unittest.TestCase):
    """validate_copies enforces whole numbers inside the range."""

    def test_accepts_strings_and_ints(self):
        """Typical GUI input (a string) is converted to an int."""
        self.assertEqual(validators.validate_copies("3"), 3)
        self.assertEqual(validators.validate_copies(" 4 "), 4)
        self.assertEqual(validators.validate_copies(5), 5)

    def test_range_boundaries(self):
        """The minimum and maximum are inclusive."""
        self.assertEqual(validators.validate_copies(config.MIN_COPIES), 1)
        top = config.MAX_COPIES_PER_TITLE
        self.assertEqual(validators.validate_copies(top), top)
        for bad in (0, -1, top + 1, 10 ** 9):
            with self.assertRaises(ValidationError, msg=bad):
                validators.validate_copies(bad)

    def test_rejects_non_integers(self):
        """Decimals, text, None, booleans and empty strings are refused."""
        for bad in ("3.5", "abc", "", None, True, False, 2.5, "1e2"):
            with self.assertRaises(ValidationError, msg=repr(bad)):
                validators.validate_copies(bad)


class TestStatus(unittest.TestCase):
    """validate_status only knows active and archived."""

    def test_valid_statuses_normalised(self):
        """Case and spaces are tolerated."""
        self.assertEqual(validators.validate_status(" Archived "),
                         "archived")

    def test_unknown_status_rejected(self):
        """Anything else, including None, is invalid."""
        for bad in ("deleted", "", None):
            with self.assertRaises(ValidationError):
                validators.validate_status(bad)


if __name__ == "__main__":
    unittest.main()
