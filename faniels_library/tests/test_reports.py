"""Tests for the analytics in ReportService (trends, rankings...)."""

import unittest
from datetime import date, timedelta

from helpers import TODAY, LibraryTestCase, build_fixture

from faniels_library import config
from faniels_library.library import Library
from faniels_library.reports import ReportService
from faniels_library.storage import CsvStorage


class EmptyLibraryCase(unittest.TestCase):
    """Reports on a library with no data at all."""

    def setUp(self):
        """Create an empty in-memory-backed library."""
        import tempfile
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.reports = ReportService(Library(CsvStorage(self.temp.name)))

    def test_everything_is_empty_and_nothing_divides_by_zero(self):
        """No loans means empty lists and None averages."""
        self.assertEqual(self.reports.top_books(), [])
        self.assertEqual(self.reports.top_members(), [])
        self.assertEqual(self.reports.genre_popularity(), [])
        self.assertIsNone(self.reports.average_loan_days())
        self.assertIsNone(self.reports.late_return_rate())
        self.assertEqual(self.reports.overdue_rows(TODAY), [])
        summary = self.reports.summary(TODAY)
        self.assertEqual(summary["total_loans"], 0)
        self.assertEqual(summary["fines_collected"], 0)

    def test_trend_has_zero_filled_months(self):
        """Even without loans the requested months are listed."""
        trend = self.reports.monthly_trend(months=3, today=TODAY)
        self.assertEqual(trend, [("2026-09", 0), ("2026-10", 0),
                                 ("2026-11", 0)])


class TestRankings(LibraryTestCase):
    """top_books / top_members ordering and limits."""

    def borrow_n(self, book, member, count):
        """Create ``count`` completed loans of a book by a member."""
        for _ in range(count):
            loan = self.library.borrow_book(book.book_id, member.member_id,
                                            TODAY - timedelta(days=20))
            self.library.return_book(loan.loan_id, TODAY - timedelta(10))

    def setUp(self):
        """Create three books with 3, 1 and 1 loans."""
        super().setUp()
        self.reports = ReportService(self.library)
        self.a = self.new_book(title="Zebra")
        self.b = self.new_book(title="Apfel")
        self.c = self.new_book(title="Mango")
        self.borrow_n(self.a, self.member, 3)
        self.borrow_n(self.b, self.member, 1)
        self.borrow_n(self.c, self.new_member("Ben"), 1)

    def test_ordered_by_loans_then_title(self):
        """Ties (Apfel vs Mango) are broken alphabetically."""
        titles = [x["title"] for x in self.reports.top_books()]
        self.assertEqual(titles, ["Zebra", "Apfel", "Mango"])

    def test_limit_and_unborrowed_books_excluded(self):
        """Clean Code was never borrowed and must not be ranked."""
        self.assertEqual(len(self.reports.top_books(limit=2)), 2)
        self.assertNotIn("Clean Code",
                         [x["title"] for x in self.reports.top_books(50)])

    def test_limit_zero(self):
        """A limit of zero returns an empty list."""
        self.assertEqual(self.reports.top_books(limit=0), [])

    def test_top_members(self):
        """The busiest member comes first with the right count."""
        top = self.reports.top_members()
        self.assertEqual((top[0]["name"], top[0]["loans"]),
                         ("Anna Schmidt", 4))

    def test_archived_books_still_ranked(self):
        """History includes books that were later withdrawn."""
        self.library.archive_book(self.a.book_id)
        self.assertEqual(self.reports.top_books()[0]["title"], "Zebra")

    def test_dormant_books(self):
        """Only active, never-borrowed books are listed."""
        self.assertEqual([b.title for b in self.reports.dormant_books()],
                         ["Clean Code"])
        self.library.archive_book(self.book.book_id)
        self.assertEqual(self.reports.dormant_books(), [])

    def test_genre_popularity(self):
        """Loans are aggregated per genre."""
        self.assertEqual(self.reports.genre_popularity(), [("Roman", 5)])


class TestTrend(LibraryTestCase):
    """monthly_trend window, ordering and year wrap-around."""

    def loan_on(self, day):
        """Create a completed loan started on ``day``."""
        book = self.new_book()
        loan = self.library.borrow_book(book.book_id,
                                        self.member.member_id, day)
        self.library.return_book(loan.loan_id, day)

    def test_counts_per_month_oldest_first(self):
        """Loans fall into the correct month buckets."""
        for day in (date(2026, 9, 3), date(2026, 9, 30),
                    date(2026, 11, 1)):
            self.loan_on(day)
        trend = ReportService(self.library).monthly_trend(3, TODAY)
        self.assertEqual(trend, [("2026-09", 2), ("2026-10", 0),
                                 ("2026-11", 1)])

    def test_year_wrap_around(self):
        """January's window reaches back into the previous year."""
        trend = ReportService(self.library).monthly_trend(
            4, date(2026, 1, 15))
        self.assertEqual([m for m, _ in trend],
                         ["2025-10", "2025-11", "2025-12", "2026-01"])

    def test_loans_outside_window_ignored(self):
        """A loan from two years ago does not appear."""
        self.loan_on(date(2024, 5, 5))
        trend = ReportService(self.library).monthly_trend(6, TODAY)
        self.assertEqual(sum(n for _, n in trend), 0)

    def test_default_window_length(self):
        """The default is the configured number of months."""
        trend = ReportService(self.library).monthly_trend(today=TODAY)
        self.assertEqual(len(trend), config.TREND_MONTHS)


class TestFinancialAndTimingStats(LibraryTestCase):
    """Average loan length, late-return rate and fines."""

    def setUp(self):
        """Use the shared fixture scenario on a fresh library."""
        super().setUp()
        self.library = Library(self.storage)
        build_fixture(self.library)
        self.reports = ReportService(self.library)

    def test_average_loan_days_uses_returned_loans_only(self):
        """Only the 10-day history loan counts (open loans excluded)."""
        self.assertEqual(self.reports.average_loan_days(), 10)

    def test_late_return_rate(self):
        """The single returned loan was on time, so the rate is 0."""
        self.assertEqual(self.reports.late_return_rate(), 0)

    def test_late_rate_with_late_and_on_time_returns(self):
        """One late of two returned loans gives 50 %."""
        loan = self.library.borrow_book("B003", "M003",
                                        TODAY - timedelta(days=50))
        self.library.return_book(loan.loan_id, TODAY)   # 22 days late
        self.assertEqual(self.reports.late_return_rate(), 0.5)

    def test_fines_collected_and_outstanding(self):
        """Collected counts closed loans; outstanding counts open ones."""
        loan = self.library.borrow_book("B003", "M003",
                                        TODAY - timedelta(days=38))
        self.library.return_book(loan.loan_id, TODAY)   # 10 days late
        fines = self.reports.fines_summary(TODAY)
        self.assertEqual(fines["collected"],
                         10 * config.FINE_PER_DAY_CENTS)
        self.assertEqual(fines["outstanding"], 300)

    def test_fine_cap_applies_in_reports(self):
        """A 400-day-late loan reports the capped fine."""
        book = self.new_book()
        # M003 is not blocked (history only), so lending is allowed.
        loan = self.library.borrow_book(
            book.book_id, "M003", TODAY - timedelta(days=400))
        rows = self.reports.overdue_rows(TODAY)
        capped = [r for r in rows if r["loan_id"] == loan.loan_id][0]
        self.assertEqual(capped["fine_cents"],
                         config.MAX_FINE_PER_LOAN_CENTS)

    def test_overdue_rows_content(self):
        """The overdue list names book, member and days late."""
        row = self.reports.overdue_rows(TODAY)[0]
        self.assertEqual((row["book"], row["member"], row["days_overdue"]),
                         ("Die Verwandlung", "Anna Müller", 12))

    def test_summary_keys(self):
        """The summary exposes every figure the GUI displays."""
        self.assertEqual(
            set(self.reports.summary(TODAY)),
            {"total_loans", "average_loan_days", "late_return_rate",
             "fines_collected", "fines_outstanding", "dormant_titles"})


if __name__ == "__main__":
    unittest.main()
