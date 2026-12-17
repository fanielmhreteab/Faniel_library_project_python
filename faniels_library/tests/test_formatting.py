"""Tests for German display formatting and table sort keys."""

import unittest
from datetime import date

import helpers  # noqa: F401

from faniels_library import formatting as fmt


class TestMoney(unittest.TestCase):
    """format_money turns cents into German euro text."""

    def test_basic_amounts(self):
        """Zero, cents only and whole euros."""
        self.assertEqual(fmt.format_money(0), "0,00 €")
        self.assertEqual(fmt.format_money(5), "0,05 €")
        self.assertEqual(fmt.format_money(25), "0,25 €")
        self.assertEqual(fmt.format_money(100), "1,00 €")

    def test_thousands_separator_is_a_dot(self):
        """German grouping uses '.' and decimals use ','."""
        self.assertEqual(fmt.format_money(123456789),
                         "1.234.567,89 €")

    def test_negative_amounts(self):
        """A minus sign precedes the amount."""
        self.assertEqual(fmt.format_money(-250), "-2,50 €")


class TestDatesAndLabels(unittest.TestCase):
    """Date, percent, day and month formatting."""

    def test_german_date(self):
        """Dates are dd.mm.yyyy; None gives an empty string."""
        self.assertEqual(fmt.format_date(date(2026, 3, 7)), "07.03.2026")
        self.assertEqual(fmt.format_date(None), "")

    def test_percent_and_days_unknown(self):
        """Unknown values read 'n/a' rather than crashing."""
        self.assertEqual(fmt.format_percent(None), "n/a")
        self.assertEqual(fmt.format_days(None), "n/a")
        self.assertEqual(fmt.format_percent(0.345), "34 %")
        self.assertEqual(fmt.format_days(25.26), "25.3 days")

    def test_month_labels_are_german(self):
        """March is 'Mär' and December 'Dez'."""
        self.assertEqual(fmt.month_label("2026-03"), "Mär 2026")
        self.assertEqual(fmt.month_label("2025-12"), "Dez 2025")


class TestSortKey(unittest.TestCase):
    """display_sort_key orders the visible cell text sensibly."""

    def ordered(self, values):
        """Return values sorted by the key."""
        return sorted(values, key=fmt.display_sort_key)

    def test_dates_sort_chronologically_not_alphabetically(self):
        """01.12.2025 comes before 02.01.2026 even though '02' < '01'."""
        self.assertEqual(
            self.ordered(["02.01.2026", "01.12.2025", "15.06.2026"]),
            ["01.12.2025", "02.01.2026", "15.06.2026"])

    def test_money_sorts_numerically(self):
        """9,00 € < 10,50 € < 1.000,00 €."""
        self.assertEqual(
            self.ordered(["1.000,00 €", "9,00 €", "10,50 €"]),
            ["9,00 €", "10,50 €", "1.000,00 €"])

    def test_counts_and_fractions(self):
        """'2 / 3' sorts by its first number; plain ints numerically."""
        self.assertEqual(self.ordered(["10", "9", "100"]),
                         ["9", "10", "100"])
        self.assertEqual(self.ordered(["3 / 3", "1 / 3", "2 / 3"]),
                         ["1 / 3", "2 / 3", "3 / 3"])

    def test_text_after_numbers_case_insensitive(self):
        """Dash placeholders and words sort after numbers."""
        self.assertEqual(self.ordered(["b", "-", "5,00 €", "A"]),
                         ["5,00 €", "-", "A", "b"])

    def test_invalid_date_falls_back_to_text(self):
        """A date like 31.02.2026 does not crash."""
        self.assertEqual(fmt.display_sort_key("31.02.2026")[0], 0)

    def test_empty_and_none(self):
        """Empty cells are sortable."""
        self.assertEqual(fmt.display_sort_key(None)[0], 1)
        self.assertEqual(fmt.display_sort_key("")[0], 1)


if __name__ == "__main__":
    unittest.main()
