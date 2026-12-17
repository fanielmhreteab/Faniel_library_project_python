"""Tests for Book, Member and Loan, including malformed rows."""

import unittest
from datetime import date, timedelta

from helpers import TODAY, VALID_ISBN13

from faniels_library import config
from faniels_library.exceptions import (AlreadyReturnedError,
                                        NoCopiesAvailableError,
                                        RecordStatusError, ValidationError)
from faniels_library.models import Book, Loan, Member


def book_row(**overrides):
    """Return a valid Book CSV row, optionally overridden."""
    row = {"book_id": "B001", "title": "Momo", "author": "Michael Ende",
           "isbn": VALID_ISBN13, "genre": "Kinderbuch",
           "total_copies": "3", "available_copies": "2",
           "status": "active"}
    row.update(overrides)
    return row


def member_row(**overrides):
    """Return a valid Member CSV row, optionally overridden."""
    row = {"member_id": "M001", "name": "Anna", "email": "a@example.de",
           "phone": "+49 30 1234567", "joined_on": "2026-01-01",
           "status": "active"}
    row.update(overrides)
    return row


def loan_row(**overrides):
    """Return a valid open Loan CSV row, optionally overridden."""
    row = {"loan_id": "L0001", "book_id": "B001", "member_id": "M001",
           "borrowed_on": "2026-10-01", "due_on": "2026-10-29",
           "returned_on": "", "fine_cents": "0"}
    row.update(overrides)
    return row


class TestBook(unittest.TestCase):
    """Book behaviour and validation."""

    def test_defaults(self):
        """A new book has all copies available and is active."""
        book = Book("B1", "T", "A", VALID_ISBN13, "G", 3)
        self.assertEqual(book.available_copies, 3)
        self.assertTrue(book.is_active())
        self.assertEqual(book.copies_on_loan(), 0)

    def test_check_out_and_in(self):
        """Copies move between shelf and loan; never above the total."""
        book = Book("B1", "T", "A", VALID_ISBN13, "G", 1)
        book.check_out()
        self.assertFalse(book.is_available())
        with self.assertRaises(NoCopiesAvailableError):
            book.check_out()
        book.check_in()
        book.check_in()                      # extra check-in is ignored
        self.assertEqual(book.available_copies, 1)

    def test_archive_and_restore_cycle(self):
        """Archiving twice or restoring an active book is an error."""
        book = Book("B1", "T", "A", VALID_ISBN13, "G", 1)
        book.archive()
        self.assertFalse(book.is_available())
        with self.assertRaises(RecordStatusError):
            book.archive()
        book.restore()
        with self.assertRaises(RecordStatusError):
            book.restore()

    def test_row_round_trip(self):
        """to_row / from_row are inverse operations."""
        book = Book.from_row(book_row())
        self.assertEqual(Book.from_row(book.to_row()).to_row(),
                         book.to_row())

    def test_missing_status_defaults_to_active(self):
        """Older files without a status column still load."""
        row = book_row()
        del row["status"]
        self.assertTrue(Book.from_row(row).is_active())

    def test_validation_rejects_bad_rows(self):
        """Each broken constraint raises ValidationError."""
        bad_rows = [
            book_row(title=""), book_row(author="   "),
            book_row(genre=""), book_row(isbn="9780132350885"),
            book_row(total_copies="0", available_copies="0"),
            book_row(total_copies="51", available_copies="1"),
            book_row(available_copies="4"),        # more than total
            book_row(available_copies="-1"),
            book_row(status="deleted"),
        ]
        for row in bad_rows:
            with self.assertRaises(ValidationError, msg=row):
                Book.from_row(row)

    def test_non_numeric_copies_raise_value_error(self):
        """int() failures surface as ValueError (storage wraps them)."""
        with self.assertRaises(ValueError):
            Book.from_row(book_row(total_copies="many"))

    def test_matches_is_case_insensitive_and_covers_fields(self):
        """Search covers title, author, isbn and genre."""
        book = Book.from_row(book_row())
        for query in ("MOMO", "ende", VALID_ISBN13[:6], "kinder"):
            self.assertTrue(book.matches(query), query)
        self.assertFalse(book.matches("zzz"))


class TestMember(unittest.TestCase):
    """Member behaviour and validation."""

    def test_can_borrow_respects_limit_and_status(self):
        """Limit reached or archived means no borrowing."""
        member = Member.from_row(member_row())
        self.assertTrue(member.can_borrow(config.MAX_LOANS_PER_MEMBER - 1))
        self.assertFalse(member.can_borrow(config.MAX_LOANS_PER_MEMBER))
        member.archive()
        self.assertFalse(member.can_borrow(0))

    def test_row_round_trip(self):
        """CSV conversion keeps dates and status."""
        member = Member.from_row(member_row())
        self.assertEqual(member.to_row(), member_row())

    def test_validation_normalises_email(self):
        """Hand-edited upper-case e-mails are normalised on load."""
        member = Member.from_row(member_row(email="ANNA@Example.DE"))
        self.assertEqual(member.email, "anna@example.de")

    def test_malformed_rows(self):
        """Bad e-mail, phone, name or date are rejected."""
        for row in (member_row(email="nope"), member_row(phone="abc"),
                    member_row(name=""), member_row(status="x")):
            with self.assertRaises(ValidationError, msg=row):
                Member.from_row(row)
        with self.assertRaises(ValueError):
            Member.from_row(member_row(joined_on="31/12/2026"))


class TestLoan(unittest.TestCase):
    """Loan dates, fines and validation."""

    def make(self, days_ago=10):
        """Return an open loan started ``days_ago`` before TODAY."""
        return Loan("L1", "B1", "M1", TODAY - timedelta(days=days_ago))

    def test_due_date_default(self):
        """The due date is the loan period after borrowing."""
        loan = self.make(0)
        self.assertEqual((loan.due_on - loan.borrowed_on).days,
                         config.LOAN_PERIOD_DAYS)

    def test_not_overdue_on_due_date(self):
        """Being exactly on the due date is still on time."""
        loan = self.make(config.LOAN_PERIOD_DAYS)
        self.assertFalse(loan.is_overdue(TODAY))
        self.assertEqual(loan.current_fine(TODAY), 0)

    def test_one_day_late_costs_one_day_fine(self):
        """One day late costs the daily rate."""
        loan = self.make(config.LOAN_PERIOD_DAYS + 1)
        self.assertTrue(loan.is_overdue(TODAY))
        self.assertEqual(loan.current_fine(TODAY),
                         config.FINE_PER_DAY_CENTS)

    def test_fine_is_capped(self):
        """A very late loan never exceeds the cap."""
        loan = self.make(1000)
        self.assertEqual(loan.current_fine(TODAY),
                         config.MAX_FINE_PER_LOAN_CENTS)

    def test_fine_for_days_edge_cases(self):
        """Zero and negative days cost nothing."""
        self.assertEqual(Loan.fine_for_days(0), 0)
        self.assertEqual(Loan.fine_for_days(-5), 0)

    def test_mark_returned_freezes_fine(self):
        """After returning, the fine no longer grows with time."""
        loan = self.make(config.LOAN_PERIOD_DAYS + 4)
        fine = loan.mark_returned(TODAY)
        self.assertEqual(fine, 4 * config.FINE_PER_DAY_CENTS)
        later = TODAY + timedelta(days=100)
        self.assertEqual(loan.current_fine(later), fine)
        self.assertFalse(loan.is_overdue(later))

    def test_double_return_refused(self):
        """A loan can only be closed once."""
        loan = self.make()
        loan.mark_returned(TODAY)
        with self.assertRaises(AlreadyReturnedError):
            loan.mark_returned(TODAY)

    def test_return_before_borrow_refused_without_side_effects(self):
        """A return date before the borrow date changes nothing."""
        loan = self.make(5)
        with self.assertRaises(ValidationError):
            loan.mark_returned(TODAY - timedelta(days=30))
        self.assertFalse(loan.is_returned())
        self.assertEqual(loan.fine_cents, 0)

    def test_duration_days(self):
        """Duration is None while open and a number once returned."""
        loan = self.make(10)
        self.assertIsNone(loan.duration_days())
        loan.mark_returned(TODAY)
        self.assertEqual(loan.duration_days(), 10)

    def test_row_round_trip(self):
        """CSV conversion keeps all fields."""
        loan = Loan.from_row(loan_row(
            returned_on="2026-11-10", fine_cents="75"))
        self.assertEqual(Loan.from_row(loan.to_row()).to_row(),
                         loan.to_row())

    def test_logically_inconsistent_rows_rejected(self):
        """Impossible dates and fines raise ValidationError."""
        bad_rows = [
            loan_row(due_on="2026-09-01"),                  # due < borrowed
            loan_row(returned_on="2026-09-01"),             # before borrow
            loan_row(fine_cents="-5"),
            loan_row(fine_cents="999999"),                  # above cap
            loan_row(fine_cents="50"),                      # open + fine
            loan_row(book_id=""),
        ]
        for row in bad_rows:
            with self.assertRaises(ValidationError, msg=row):
                Loan.from_row(row)

    def test_unparseable_or_missing_dates_raise_value_error(self):
        """Garbage and empty dates surface as ValueError."""
        for row in (loan_row(borrowed_on="yesterday"),
                    loan_row(borrowed_on=""), loan_row(due_on=""),
                    loan_row(returned_on="2026-13-45")):
            with self.assertRaises(ValueError, msg=row):
                Loan.from_row(row)

    def test_from_row_accepts_future_dates_structurally(self):
        """Structure is validated; 'today' is not baked into the file."""
        row = loan_row(borrowed_on="2999-01-01", due_on="2999-01-29")
        self.assertEqual(Loan.from_row(row).borrowed_on, date(2999, 1, 1))


if __name__ == "__main__":
    unittest.main()
