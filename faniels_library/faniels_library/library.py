"""

:class:`Library` coordinates books, members and loans.  It enforces the
rules (borrowing limit, availability, overdue block, fines), protects
data integrity (archive instead of delete, referential checks,
consistency validation on load) and keeps memory and disk in step:
every change runs inside a transaction that is rolled back completely
if the data cannot be saved.


"""

import copy
from contextlib import contextmanager
from datetime import date

from . import config
from .exceptions import (ActiveLoanError, BookNotFoundError,
                         BorrowLimitError, DataIntegrityError,
                         DuplicateRecordError, LoanNotFoundError,
                         MemberNotFoundError, OverdueLoansError,
                         RecordStatusError, ReferentialIntegrityError,
                         ValidationError)
from .isbn import canonical_key, validate_isbn
from .models import Book, Loan, Member
from .validators import (require_text, validate_copies, validate_email,
                         validate_phone)


class Library:
    """Manage the catalogue, the membership and all borrowing activity."""

    def __init__(self, storage):
        """Create an empty library backed by the given storage object."""
        self.storage = storage
        self.books = []
        self.members = []
        self.loans = []
        self._depth = 0             # nesting level of open transactions

    
    # Loading, saving and transactions
    
    def load(self):
        """Recover from any interrupted save, then load and verify data.

        Raises StorageError for unreadable/malformed files and
        DataIntegrityError when the tables contradict each other.
        """
        self.storage.recover()
        books = self.storage.load_books()
        members = self.storage.load_members()
        loans = self.storage.load_loans()
        problems = self.find_integrity_problems(books, members, loans)
        if problems:
            shown = "\n".join(problems[:5])
            more = len(problems) - 5
            suffix = f"\n...and {more} more." if more > 0 else ""
            raise DataIntegrityError(
                f"The data files are inconsistent:\n{shown}{suffix}")
        self.books, self.members, self.loans = books, members, loans

    def save(self):
        """Persist all three tables in one all-or-nothing operation."""
        self.storage.save_all(self.books, self.members, self.loans)

    @contextmanager
    def transaction(self):
        """Group changes so that they are saved together or not at all.

        On an error - a broken rule or a failed save - the in-memory
        data is restored to how it was before the block started, so
        memory and disk can never disagree.  Transactions nest: only the
        outermost one writes to disk, which makes bulk imports fast.
        """
        snapshot = copy.deepcopy((self.books, self.members, self.loans))
        outermost = self._depth == 0
        self._depth += 1
        try:
            yield
            if outermost:
                self.save()
        except Exception:
            self.books, self.members, self.loans = snapshot
            raise
        finally:
            self._depth -= 1

    @staticmethod
    def _next_id(prefix, existing_ids, width):
        """Return the next free id such as ``B011`` or ``L0042``."""
        highest = 0
        for identifier in existing_ids:
            digits = identifier[len(prefix):]
            if digits.isdigit():
                highest = max(highest, int(digits))
        return f"{prefix}{highest + 1:0{width}d}"

   
    # Integrity verification
    
    @staticmethod
    def find_integrity_problems(books, members, loans):
        """Return a list of human-readable consistency problems.

        Checks: duplicate ids, duplicate ISBNs/e-mails, loans that point
        at unknown books or members, and book availability counts that
        disagree with the number of open loans.
        """
        problems = []
        for label, items, attr in (("book", books, "book_id"),
                                   ("member", members, "member_id"),
                                   ("loan", loans, "loan_id")):
            seen = set()
            for item in items:
                identifier = getattr(item, attr)
                if identifier in seen:
                    problems.append(f"Duplicate {label} id {identifier}.")
                seen.add(identifier)
        isbns = {}
        for book in books:
            key = canonical_key(book.isbn)
            if key in isbns:
                problems.append(
                    f"Books {isbns[key]} and {book.book_id} share an ISBN.")
            isbns[key] = book.book_id
        emails = {}
        for member in members:
            if member.email in emails:
                problems.append(f"Members {emails[member.email]} and "
                                f"{member.member_id} share an e-mail.")
            emails[member.email] = member.member_id
        book_ids = {b.book_id for b in books}
        member_ids = {m.member_id for m in members}
        open_by_book = {}
        for loan in loans:
            if loan.book_id not in book_ids:
                problems.append(
                    f"Loan {loan.loan_id} refers to unknown book "
                    f"{loan.book_id}.")
            if loan.member_id not in member_ids:
                problems.append(
                    f"Loan {loan.loan_id} refers to unknown member "
                    f"{loan.member_id}.")
            if not loan.is_returned():
                open_by_book[loan.book_id] = \
                    open_by_book.get(loan.book_id, 0) + 1
        for book in books:
            expected = book.total_copies - open_by_book.get(book.book_id, 0)
            if book.available_copies != expected:
                problems.append(
                    f"{book.book_id} shows {book.available_copies} copies "
                    f"available but its loans imply {expected}.")
        return problems

    def validate_integrity(self):
        """Return the consistency problems of the data held in memory."""
        return self.find_integrity_problems(
            self.books, self.members, self.loans)

    
    # Catalogue management
    
    def get_book(self, book_id):
        """Return the book with this id or raise BookNotFoundError."""
        for book in self.books:
            if book.book_id == book_id:
                return book
        raise BookNotFoundError(f"Book '{book_id}' was not found.")

    def add_book(self, title, author, isbn, genre, copies):
        """Validate the input, add a new book and save the catalogue."""
        title = require_text(title, "Title")
        author = require_text(author, "Author")
        genre = require_text(genre, "Genre")
        isbn = validate_isbn(isbn)
        copies = validate_copies(copies)
        key = canonical_key(isbn)
        for other in self.books:
            if canonical_key(other.isbn) == key:
                state = "" if other.is_active() else " (archived)"
                raise DuplicateRecordError(
                    f"ISBN {isbn} already belongs to '{other.title}' "
                    f"[{other.book_id}]{state}.")
        with self.transaction():
            book_id = self._next_id("B", [b.book_id for b in self.books], 3)
            book = Book(book_id, title, author, isbn, genre, copies)
            self.books.append(book)
        return self.get_book(book_id)

    def set_total_copies(self, book_id, copies):
        """Change how many copies the library owns.

        The new total may not be lower than the number of copies that
        are currently on loan.
        """
        copies = validate_copies(copies)
        book = self.get_book(book_id)
        if not book.is_active():
            raise RecordStatusError(
                f"'{book.title}' is archived; restore it before editing.")
        if copies < book.copies_on_loan():
            raise ValidationError(
                f"{book.copies_on_loan()} copies are on loan, so the total "
                "cannot be lower than that.")
        with self.transaction():
            book = self.get_book(book_id)
            book.available_copies += copies - book.total_copies
            book.total_copies = copies
        return self.get_book(book_id)

    def archive_book(self, book_id):
        """Retire a book from lending; its loan history is preserved."""
        if self.loans_for_book(book_id, open_only=True):
            raise ActiveLoanError(
                "This book has copies on loan; wait until they are "
                "returned before archiving it.")
        with self.transaction():
            self.get_book(book_id).archive()
        return self.get_book(book_id)

    def restore_book(self, book_id):
        """Return an archived book to the active catalogue."""
        with self.transaction():
            self.get_book(book_id).restore()
        return self.get_book(book_id)

    def delete_book(self, book_id):
        """Permanently delete a book that was never borrowed.

        Books that appear in any loan record (open or historical) can
        only be archived; erasing them would orphan the history.
        """
        book = self.get_book(book_id)
        if self.loans_for_book(book_id):
            raise ReferentialIntegrityError(
                f"'{book.title}' appears in loan records and cannot be "
                "deleted. Archive it instead.")
        with self.transaction():
            self.books.remove(self.get_book(book_id))
        return book

    def search_books(self, query="", available_only=False,
                     include_archived=False):
        """Return books matching the query (all books if it is empty)."""
        results = []
        for book in self.books:
            if not include_archived and not book.is_active():
                continue
            if query and not book.matches(query):
                continue
            if available_only and not book.is_available():
                continue
            results.append(book)
        return results

    
    # Membership management
    
    def get_member(self, member_id):
        """Return the member with this id or raise MemberNotFoundError."""
        for member in self.members:
            if member.member_id == member_id:
                return member
        raise MemberNotFoundError(f"Member '{member_id}' was not found.")

    def register_member(self, name, email, phone, joined_on=None):
        """Validate the input, register a new member and save."""
        name = require_text(name, "Name")
        email = validate_email(email)
        phone = validate_phone(phone)
        for other in self.members:
            if other.email == email:
                state = "" if other.is_active() else " (archived)"
                raise DuplicateRecordError(
                    f"E-mail {email} already belongs to {other.name} "
                    f"[{other.member_id}]{state}.")
        with self.transaction():
            member_id = self._next_id(
                "M", [m.member_id for m in self.members], 3)
            self.members.append(
                Member(member_id, name, email, phone, joined_on))
        return self.get_member(member_id)

    def archive_member(self, member_id):
        """Deactivate a member; their loan history is preserved."""
        member = self.get_member(member_id)
        if self.loans_for_member(member_id, open_only=True):
            raise ActiveLoanError(
                f"{member.name} still has books on loan.")
        with self.transaction():
            self.get_member(member_id).archive()
        return self.get_member(member_id)

    def restore_member(self, member_id):
        """Reactivate an archived member."""
        with self.transaction():
            self.get_member(member_id).restore()
        return self.get_member(member_id)

    def delete_member(self, member_id):
        """Permanently delete a member who never borrowed anything."""
        member = self.get_member(member_id)
        if self.loans_for_member(member_id):
            raise ReferentialIntegrityError(
                f"{member.name} appears in loan records and cannot be "
                "deleted. Archive the member instead.")
        with self.transaction():
            self.members.remove(self.get_member(member_id))
        return member

    def search_members(self, query="", include_archived=False):
        """Return members matching the query (all if it is empty)."""
        return [m for m in self.members
                if (include_archived or m.is_active())
                and (not query or m.matches(query))]

   
    # Circulation: borrowing and returning
   
    def get_loan(self, loan_id):
        """Return the loan with this id or raise LoanNotFoundError."""
        for loan in self.loans:
            if loan.loan_id == loan_id:
                return loan
        raise LoanNotFoundError(f"Loan '{loan_id}' was not found.")

    def loans_for_member(self, member_id, open_only=False):
        """Return a member's loans, optionally only the unreturned ones."""
        return [loan for loan in self.loans
                if loan.member_id == member_id
                and not (open_only and loan.is_returned())]

    def loans_for_book(self, book_id, open_only=False):
        """Return a book's loans, optionally only the unreturned ones."""
        return [loan for loan in self.loans
                if loan.book_id == book_id
                and not (open_only and loan.is_returned())]

    def active_loans(self):
        """Return every loan whose book has not yet been returned."""
        return [loan for loan in self.loans if not loan.is_returned()]

    def overdue_loans(self, today=None):
        """Return every open loan that is past its due date."""
        return [loan for loan in self.active_loans()
                if loan.is_overdue(today)]

    def borrow_book(self, book_id, member_id, today=None):
        """Lend a book to a member after checking every library rule."""
        today = today or date.today()
        book = self.get_book(book_id)
        member = self.get_member(member_id)
        if not book.is_active():
            raise RecordStatusError(
                f"'{book.title}' is archived and cannot be lent.")
        if not member.is_active():
            raise RecordStatusError(
                f"{member.name} is archived; restore the member first.")
        open_loans = self.loans_for_member(member_id, open_only=True)
        # Rule 1: members with late books must return them first.
        if any(loan.is_overdue(today) for loan in open_loans):
            raise OverdueLoansError(
                f"{member.name} has overdue books and cannot borrow "
                "until they are returned.")
        # Rule 2: respect the per-member borrowing limit.
        if not member.can_borrow(len(open_loans)):
            raise BorrowLimitError(
                f"{member.name} already holds "
                f"{config.MAX_LOANS_PER_MEMBER} books (the limit).")
        with self.transaction():
            # Rule 3: a copy must be on the shelf (raises if none left).
            self.get_book(book_id).check_out()
            loan_id = self._next_id("L", [x.loan_id for x in self.loans], 4)
            self.loans.append(Loan(loan_id, book_id, member_id, today))
        return self.get_loan(loan_id)

    def return_book(self, loan_id, today=None):
        """Close a loan, restock the book and return the fine in cents."""
        self.get_loan(loan_id)            # fail early with a clear error
        with self.transaction():
            loan = self.get_loan(loan_id)
            fine = loan.mark_returned(today)   # raises if already returned
            self.get_book(loan.book_id).check_in()
        return fine

    
    # Headline statistics (detailed analytics live in reports.py)
    
    def total_outstanding_fines(self, today=None):
        """Return the sum of fines (cents) on loans that are still open."""
        return sum(loan.current_fine(today) for loan in self.active_loans())

    def genre_counts(self):
        """Return a dictionary mapping each genre to its active titles."""
        counts = {}
        for book in self.books:
            if book.is_active():
                counts[book.genre] = counts.get(book.genre, 0) + 1
        return counts

    def statistics(self, today=None):
        """Return a dictionary of headline numbers for the dashboard."""
        active_books = [b for b in self.books if b.is_active()]
        return {
            "titles": len(active_books),
            "copies": sum(b.total_copies for b in active_books),
            "available": sum(b.available_copies for b in active_books),
            "members": sum(1 for m in self.members if m.is_active()),
            "archived_books": len(self.books) - len(active_books),
            "archived_members": sum(
                1 for m in self.members if not m.is_active()),
            "active_loans": len(self.active_loans()),
            "overdue": len(self.overdue_loans(today)),
            "fines": self.total_outstanding_fines(today),
            "total_loans": len(self.loans),
        }
