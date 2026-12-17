"""Business-logic tests: catalogue, members, circulation, integrity."""

import unittest
from datetime import timedelta
from unittest import mock

from helpers import (TODAY, VALID_ISBN10, VALID_ISBN13, LibraryTestCase,
                     build_fixture, make_isbn)

from faniels_library import config
from faniels_library.exceptions import (ActiveLoanError, AlreadyReturnedError,
                                        BookNotFoundError, BorrowLimitError,
                                        DuplicateRecordError,
                                        LoanNotFoundError,
                                        MemberNotFoundError,
                                        NoCopiesAvailableError,
                                        OverdueLoansError, RecordStatusError,
                                        ReferentialIntegrityError,
                                        StorageError, ValidationError)
from faniels_library.library import Library


class TestCatalogue(LibraryTestCase):
    """Adding, validating, searching and editing books."""

    def test_add_book_assigns_sequential_ids(self):
        """Ids are generated automatically."""
        self.assertEqual(self.book.book_id, "B001")
        self.assertEqual(self.new_book().book_id, "B002")

    def test_isbn_hyphens_cleaned(self):
        """Hyphenated input is stored without hyphens."""
        book = self.library.add_book("T", "A", "978-3-15-009900-1",
                                     "G", 1)
        self.assertEqual(book.isbn, "9783150099001")

    def test_wrong_checksum_rejected(self):
        """A mistyped digit is caught by the checksum."""
        with self.assertRaisesRegex(ValidationError, "check digit"):
            self.library.add_book("T", "A", "9780132350885", "G", 1)

    def test_duplicate_isbn_across_formats(self):
        """Entering the ISBN-10 of an existing ISBN-13 is a duplicate."""
        with self.assertRaises(DuplicateRecordError):
            self.library.add_book("Copy", "A", VALID_ISBN10, "G", 1)

    def test_duplicate_detected_even_when_archived(self):
        """An archived book still blocks re-adding the same ISBN."""
        self.library.archive_book(self.book.book_id)
        with self.assertRaisesRegex(DuplicateRecordError, "archived"):
            self.library.add_book("Again", "A", VALID_ISBN13, "G", 1)

    def test_bad_copy_counts(self):
        """Zero, negative, text, decimal and huge counts are refused."""
        for bad in (0, -3, "abc", "2.5", 51, None):
            with self.assertRaises(ValidationError, msg=bad):
                self.library.add_book("T", "A", make_isbn(9), "G", bad)
        self.assertEqual(len(self.library.books), 1)    # nothing added

    def test_empty_fields_rejected(self):
        """Blank title, author or genre are refused."""
        for args in (("", "A", "G"), ("T", " ", "G"), ("T", "A", "")):
            with self.assertRaises(ValidationError):
                self.library.add_book(args[0], args[1], make_isbn(9),
                                      args[2], 1)

    def test_search(self):
        """Search is case-insensitive; no match gives an empty list."""
        self.assertEqual(len(self.library.search_books("CLEAN")), 1)
        self.assertEqual(self.library.search_books("zzz"), [])

    def test_available_only_filter(self):
        """Books with no free copy are hidden by the filter."""
        member = self.new_member()
        self.library.borrow_book(self.book.book_id, member.member_id,
                                 TODAY)
        self.assertEqual(
            self.library.search_books(available_only=True), [])

    def test_unknown_book(self):
        """Missing ids raise BookNotFoundError."""
        with self.assertRaises(BookNotFoundError):
            self.library.get_book("B999")

    def test_set_total_copies_adjusts_availability(self):
        """Increasing copies adds shelf copies; decreasing removes them."""
        book = self.new_book(copies=3)
        member = self.new_member()
        self.library.borrow_book(book.book_id, member.member_id, TODAY)
        book = self.library.set_total_copies(book.book_id, 5)
        self.assertEqual((book.total_copies, book.available_copies), (5, 4))
        book = self.library.set_total_copies(book.book_id, 1)
        self.assertEqual((book.total_copies, book.available_copies), (1, 0))

    def test_cannot_reduce_copies_below_on_loan(self):
        """You cannot own fewer copies than are currently borrowed."""
        book = self.new_book(copies=3)
        for _ in range(2):
            self.library.borrow_book(
                book.book_id, self.new_member().member_id, TODAY)
        with self.assertRaisesRegex(ValidationError, "on loan"):
            self.library.set_total_copies(book.book_id, 1)
        self.assertEqual(self.library.get_book(book.book_id).total_copies, 3)

    def test_copies_range_enforced_on_edit(self):
        """The same limits apply when editing."""
        for bad in (0, config.MAX_COPIES_PER_TITLE + 1, "x"):
            with self.assertRaises(ValidationError):
                self.library.set_total_copies(self.book.book_id, bad)

    def test_cannot_edit_archived_book(self):
        """Archived books are frozen until restored."""
        self.library.archive_book(self.book.book_id)
        with self.assertRaises(RecordStatusError):
            self.library.set_total_copies(self.book.book_id, 2)


class TestMembers(LibraryTestCase):
    """Registering and validating members."""

    def test_invalid_email_rejected(self):
        """A malformed e-mail raises ValidationError."""
        with self.assertRaises(ValidationError):
            self.library.register_member("Bob", "not-an-email",
                                         "+49 30 1234567")

    def test_invalid_phone_rejected(self):
        """Letters in the phone number are refused."""
        with self.assertRaises(ValidationError):
            self.library.register_member("Bob", "b@example.de", "abc")

    def test_duplicate_email_case_insensitive(self):
        """E-mail addresses are unique regardless of case."""
        with self.assertRaises(DuplicateRecordError):
            self.library.register_member(
                "Bob", self.member.email.upper(), "+49 30 1234567")

    def test_duplicate_email_with_archived_member(self):
        """Re-registering an archived member is refused with a hint."""
        self.library.archive_member(self.member.member_id)
        with self.assertRaisesRegex(DuplicateRecordError, "archived"):
            self.library.register_member(
                "Again", self.member.email, "+49 30 1234567")

    def test_unknown_member(self):
        """Missing ids raise MemberNotFoundError."""
        with self.assertRaises(MemberNotFoundError):
            self.library.get_member("M999")


class TestArchivingAndReferentialIntegrity(LibraryTestCase):
    """Archive instead of delete; history is never orphaned."""

    def test_archive_hides_from_default_search_only(self):
        """Archived books vanish from normal search but remain stored."""
        self.library.archive_book(self.book.book_id)
        self.assertEqual(self.library.search_books(), [])
        self.assertEqual(
            len(self.library.search_books(include_archived=True)), 1)

    def test_restore_brings_book_back(self):
        """Restoring makes the book lendable again."""
        self.library.archive_book(self.book.book_id)
        self.library.restore_book(self.book.book_id)
        self.assertTrue(self.library.get_book(self.book.book_id)
                        .is_available())

    def test_cannot_archive_twice_or_restore_active(self):
        """Status changes must make sense."""
        self.library.archive_book(self.book.book_id)
        with self.assertRaises(RecordStatusError):
            self.library.archive_book(self.book.book_id)
        self.library.restore_book(self.book.book_id)
        with self.assertRaises(RecordStatusError):
            self.library.restore_book(self.book.book_id)

    def test_cannot_archive_book_or_member_with_open_loan(self):
        """Open loans block archiving."""
        self.library.borrow_book(self.book.book_id,
                                 self.member.member_id, TODAY)
        with self.assertRaises(ActiveLoanError):
            self.library.archive_book(self.book.book_id)
        with self.assertRaises(ActiveLoanError):
            self.library.archive_member(self.member.member_id)

    def test_can_archive_after_return(self):
        """Once everything is returned archiving is allowed."""
        loan = self.library.borrow_book(
            self.book.book_id, self.member.member_id, TODAY)
        self.library.return_book(loan.loan_id, TODAY)
        self.library.archive_book(self.book.book_id)
        self.library.archive_member(self.member.member_id)

    def test_delete_blocked_for_records_in_history(self):
        """Books and members with loan history cannot be deleted."""
        loan = self.library.borrow_book(
            self.book.book_id, self.member.member_id, TODAY)
        self.library.return_book(loan.loan_id, TODAY)   # history only
        with self.assertRaises(ReferentialIntegrityError):
            self.library.delete_book(self.book.book_id)
        with self.assertRaises(ReferentialIntegrityError):
            self.library.delete_member(self.member.member_id)
        self.assertEqual(self.library.validate_integrity(), [])

    def test_delete_allowed_for_unused_records(self):
        """A record that was never borrowed can be removed."""
        unused = self.new_book()
        newcomer = self.new_member()
        self.library.delete_book(unused.book_id)
        self.library.delete_member(newcomer.member_id)
        with self.assertRaises(BookNotFoundError):
            self.library.get_book(unused.book_id)

    def test_next_id_follows_highest_existing_id(self):
        """A freed id may be reused only when no history refers to it."""
        extra = self.new_book()
        self.library.delete_book(extra.book_id)
        self.assertEqual(self.new_book().book_id, extra.book_id)

    def test_archived_records_cannot_be_lent(self):
        """Lending an archived book or to an archived member fails."""
        member = self.new_member()
        other = self.new_book()
        self.library.archive_book(other.book_id)
        with self.assertRaises(RecordStatusError):
            self.library.borrow_book(other.book_id, member.member_id, TODAY)
        self.library.archive_member(member.member_id)
        with self.assertRaises(RecordStatusError):
            self.library.borrow_book(self.book.book_id, member.member_id,
                                     TODAY)

    def test_history_survives_archiving(self):
        """Loans still resolve to their archived book and member."""
        loan = self.library.borrow_book(
            self.book.book_id, self.member.member_id, TODAY)
        self.library.return_book(loan.loan_id, TODAY)
        self.library.archive_book(self.book.book_id)
        self.library.archive_member(self.member.member_id)
        fresh = self.reload()
        self.assertEqual(len(fresh.loans), 1)
        self.assertFalse(fresh.get_book(self.book.book_id).is_active())
        self.assertEqual(fresh.validate_integrity(), [])

    def test_statistics_count_archived_separately(self):
        """Archived records are excluded from headline numbers."""
        self.library.archive_book(self.book.book_id)
        stats = self.library.statistics(TODAY)
        self.assertEqual((stats["titles"], stats["archived_books"]), (0, 1))


class TestCirculation(LibraryTestCase):
    """Borrowing, returning, fines and the rules around them."""

    def test_borrow_reduces_availability_and_sets_due_date(self):
        """Borrowing the only copy leaves none available."""
        loan = self.library.borrow_book(
            self.book.book_id, self.member.member_id, TODAY)
        self.assertEqual(self.book.available_copies, 0)
        self.assertEqual(loan.due_on, TODAY + timedelta(
            days=config.LOAN_PERIOD_DAYS))

    def test_no_copies_left(self):
        """A second borrower cannot take the same single copy."""
        other = self.new_member()
        self.library.borrow_book(self.book.book_id,
                                 self.member.member_id, TODAY)
        with self.assertRaises(NoCopiesAvailableError):
            self.library.borrow_book(self.book.book_id,
                                     other.member_id, TODAY)
        self.assertEqual(len(self.library.loans), 1)

    def test_borrow_limit_boundary(self):
        """The limit-th book is fine, the next one is refused."""
        for _ in range(config.MAX_LOANS_PER_MEMBER):
            self.library.borrow_book(
                self.new_book().book_id, self.member.member_id, TODAY)
        with self.assertRaises(BorrowLimitError):
            self.library.borrow_book(
                self.new_book().book_id, self.member.member_id, TODAY)

    def test_returning_frees_a_slot(self):
        """After returning one book the member can borrow again."""
        loans = [self.library.borrow_book(
            self.new_book().book_id, self.member.member_id, TODAY)
            for _ in range(config.MAX_LOANS_PER_MEMBER)]
        self.library.return_book(loans[0].loan_id, TODAY)
        self.library.borrow_book(self.new_book().book_id,
                                 self.member.member_id, TODAY)

    def test_fine_amounts(self):
        """On time = free; 10 days late = 10 x daily fine."""
        loan = self.library.borrow_book(
            self.book.book_id, self.member.member_id, TODAY)
        due = loan.due_on
        self.assertEqual(self.library.return_book(
            loan.loan_id, due + timedelta(days=10)),
            10 * config.FINE_PER_DAY_CENTS)

    def test_return_restocks_book(self):
        """The book is available again after a return."""
        loan = self.library.borrow_book(
            self.book.book_id, self.member.member_id, TODAY)
        self.library.return_book(loan.loan_id, TODAY)
        self.assertEqual(self.book.available_copies, 1)

    def test_double_return_rejected_and_state_unchanged(self):
        """A second return fails and does not over-stock the book."""
        loan = self.library.borrow_book(
            self.book.book_id, self.member.member_id, TODAY)
        self.library.return_book(loan.loan_id, TODAY)
        with self.assertRaises(AlreadyReturnedError):
            self.library.return_book(loan.loan_id, TODAY)
        self.assertEqual(self.library.get_book(
            self.book.book_id).available_copies, 1)

    def test_return_before_borrow_date_rejected(self):
        """Time travel is refused and the loan stays open."""
        loan = self.library.borrow_book(
            self.book.book_id, self.member.member_id, TODAY)
        with self.assertRaises(ValidationError):
            self.library.return_book(loan.loan_id,
                                     TODAY - timedelta(days=1))
        self.assertEqual(len(self.library.active_loans()), 1)
        self.assertEqual(self.library.get_book(
            self.book.book_id).available_copies, 0)

    def test_unknown_loan(self):
        """Returning an unknown loan raises LoanNotFoundError."""
        with self.assertRaises(LoanNotFoundError):
            self.library.return_book("L9999")

    def test_overdue_member_blocked_until_return(self):
        """Overdue books block new loans, returning unblocks."""
        old = TODAY - timedelta(days=40)
        loan = self.library.borrow_book(
            self.book.book_id, self.member.member_id, old)
        other = self.new_book()
        with self.assertRaises(OverdueLoansError):
            self.library.borrow_book(other.book_id,
                                     self.member.member_id, TODAY)
        self.library.return_book(loan.loan_id, TODAY)
        self.library.borrow_book(other.book_id,
                                 self.member.member_id, TODAY)

    def test_unknown_ids_in_borrow(self):
        """Unknown book or member ids give specific errors."""
        with self.assertRaises(BookNotFoundError):
            self.library.borrow_book("B999", self.member.member_id, TODAY)
        with self.assertRaises(MemberNotFoundError):
            self.library.borrow_book(self.book.book_id, "M999", TODAY)

    def test_outstanding_fines_total(self):
        """Fines on open overdue loans are summed."""
        build = Library(self.storage)
        build_fixture(build)
        self.assertEqual(build.total_outstanding_fines(TODAY), 300)


class TestTransactions(LibraryTestCase):
    """Memory is rolled back whenever a save fails or a rule trips."""

    def failing_save(self):
        """Patch save_all to fail like a full disk."""
        return mock.patch.object(
            self.storage, "save_all",
            side_effect=StorageError("disk full"))

    def test_failed_save_rolls_back_add_book(self):
        """The book list is unchanged and the id is not consumed."""
        with self.failing_save():
            with self.assertRaises(StorageError):
                self.library.add_book("New", "A", make_isbn(7), "G", 1)
        self.assertEqual(len(self.library.books), 1)
        self.assertEqual(self.new_book().book_id, "B002")

    def test_failed_save_rolls_back_borrow(self):
        """No loan is created and the copy is still on the shelf."""
        with self.failing_save():
            with self.assertRaises(StorageError):
                self.library.borrow_book(self.book.book_id,
                                         self.member.member_id, TODAY)
        self.assertEqual(self.library.loans, [])
        self.assertEqual(self.library.get_book(
            self.book.book_id).available_copies, 1)

    def test_failed_save_rolls_back_return(self):
        """The loan stays open and the book stays checked out."""
        loan = self.library.borrow_book(
            self.book.book_id, self.member.member_id, TODAY)
        with self.failing_save():
            with self.assertRaises(StorageError):
                self.library.return_book(loan.loan_id, TODAY)
        self.assertFalse(self.library.get_loan(loan.loan_id).is_returned())
        self.assertEqual(self.library.get_book(
            self.book.book_id).available_copies, 0)

    def test_failed_save_rolls_back_archive_and_copies(self):
        """Status and copy counts revert too."""
        with self.failing_save():
            with self.assertRaises(StorageError):
                self.library.archive_book(self.book.book_id)
            with self.assertRaises(StorageError):
                self.library.set_total_copies(self.book.book_id, 4)
        book = self.library.get_book(self.book.book_id)
        self.assertTrue(book.is_active())
        self.assertEqual(book.total_copies, 1)

    def test_memory_and_disk_agree_after_failure(self):
        """After a failed save, reloading gives what memory holds."""
        with self.failing_save():
            with self.assertRaises(StorageError):
                self.new_book()
        self.assertEqual(len(self.reload().books), len(self.library.books))

    def test_nested_transactions_save_once(self):
        """A bulk operation touches the disk exactly once."""
        with mock.patch.object(self.storage, "save_all",
                               wraps=self.storage.save_all) as spy:
            with self.library.transaction():
                for _ in range(5):
                    self.new_book()
        self.assertEqual(spy.call_count, 1)
        self.assertEqual(len(self.reload().books), 6)

    def test_inner_failure_keeps_earlier_work_in_outer_block(self):
        """A rule violation inside a bulk block undoes only that step."""
        other = self.new_member()
        with self.library.transaction():
            self.library.borrow_book(self.book.book_id,
                                     self.member.member_id, TODAY)
            with self.assertRaises(NoCopiesAvailableError):
                self.library.borrow_book(self.book.book_id,
                                         other.member_id, TODAY)
        fresh = self.reload()
        self.assertEqual(len(fresh.loans), 1)
        self.assertEqual(fresh.validate_integrity(), [])

    def test_outer_failure_undoes_all_inner_work(self):
        """If the final save fails, every step of the block is undone."""
        with self.failing_save():
            with self.assertRaises(StorageError):
                with self.library.transaction():
                    self.new_book()
                    self.new_book()
        self.assertEqual(len(self.library.books), 1)

    def test_exception_in_block_restores_state(self):
        """Any exception, not just library errors, triggers rollback."""
        with self.assertRaises(RuntimeError):
            with self.library.transaction():
                self.new_book()
                raise RuntimeError("boom")
        self.assertEqual(len(self.library.books), 1)


if __name__ == "__main__":
    unittest.main()
