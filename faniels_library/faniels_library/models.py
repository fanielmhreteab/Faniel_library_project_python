"""Domain classes for Faniel's Library: Book, Member and Loan.

Each class keeps its own data, knows how to validate its own state
(``validate``) and how to convert itself to and from a CSV row.  """

from datetime import date, datetime, timedelta

from . import config
from .exceptions import (AlreadyReturnedError, NoCopiesAvailableError,
                         RecordStatusError, ValidationError)
from .isbn import validate_isbn
from .validators import (require_text, validate_email, validate_phone,
                         validate_status)


def parse_date(text):
    """Convert an ISO date string to a ``date``; return None if empty."""
    text = (text or "").strip()
    if not text:
        return None
    return datetime.strptime(text, config.DATE_FORMAT).date()


def format_iso(value):
    """Convert a ``date`` to its ISO string; return '' for None."""
    return value.strftime(config.DATE_FORMAT) if value else ""


class _StatusMixin:
    """Shared archive / restore behaviour for Book and Member."""

    status = config.STATUS_ACTIVE

    def is_active(self):
        """Return True while the record may be used for new loans."""
        return self.status == config.STATUS_ACTIVE

    def archive(self):
        """Mark the record as archived (kept for history, not deleted)."""
        if not self.is_active():
            raise RecordStatusError(f"{self} is already archived.")
        self.status = config.STATUS_ARCHIVED

    def restore(self):
        """Bring an archived record back into normal use."""
        if self.is_active():
            raise RecordStatusError(f"{self} is not archived.")
        self.status = config.STATUS_ACTIVE


class Book(_StatusMixin):
    """A title in the catalogue, possibly with several physical copies."""

    FIELDS = ["book_id", "title", "author", "isbn", "genre",
              "total_copies", "available_copies", "status"]

    def __init__(self, book_id, title, author, isbn, genre,
                 total_copies, available_copies=None,
                 status=config.STATUS_ACTIVE):
        """Create a book; all copies start available unless stated."""
        self.book_id = book_id
        self.title = title
        self.author = author
        self.isbn = isbn
        self.genre = genre
        self.total_copies = int(total_copies)
        # Default: nothing has been borrowed yet.
        if available_copies is None:
            available_copies = self.total_copies
        self.available_copies = int(available_copies)
        self.status = status

    def validate(self):
        """Check every field against the library's data constraints.

        Returns ``self`` so it can be chained; raises ValidationError.
        """
        self.title = require_text(self.title, "Title")
        self.author = require_text(self.author, "Author")
        self.genre = require_text(self.genre, "Genre")
        self.isbn = validate_isbn(self.isbn)
        self.status = validate_status(self.status)
        if not (config.MIN_COPIES <= self.total_copies
                <= config.MAX_COPIES_PER_TITLE):
            raise ValidationError(
                f"{self.book_id}: total copies must be between "
                f"{config.MIN_COPIES} and {config.MAX_COPIES_PER_TITLE}.")
        if not 0 <= self.available_copies <= self.total_copies:
            raise ValidationError(
                f"{self.book_id}: available copies "
                f"({self.available_copies}) must be between 0 and the "
                f"total ({self.total_copies}).")
        return self

    def copies_on_loan(self):
        """Return how many copies are currently out of the library."""
        return self.total_copies - self.available_copies

    def is_available(self):
        """Return True if the book is active and a copy is on the shelf."""
        return self.is_active() and self.available_copies > 0

    def check_out(self):
        """Reduce the available count by one (a copy leaves the shelf)."""
        if self.available_copies <= 0:
            raise NoCopiesAvailableError(
                f"No copies of '{self.title}' are currently available.")
        self.available_copies -= 1

    def check_in(self):
        """Increase the available count by one (a copy is returned)."""
        # Never let the count exceed the number of copies we own.
        if self.available_copies < self.total_copies:
            self.available_copies += 1

    def matches(self, query):
        """Return True if the query appears in title, author, ISBN or genre."""
        query = query.strip().lower()
        haystack = " ".join(
            [self.title, self.author, self.isbn, self.genre]).lower()
        return query in haystack

    def to_row(self):
        """Return the book as a dictionary ready for ``csv.DictWriter``."""
        return {name: getattr(self, name) for name in self.FIELDS}

    @classmethod
    def from_row(cls, row):
        """Build and validate a Book from a CSV row dictionary."""
        return cls(row["book_id"], row["title"], row["author"],
                   row["isbn"], row["genre"], row["total_copies"],
                   row["available_copies"],
                   row.get("status") or config.STATUS_ACTIVE).validate()

    def __str__(self):
        """Return a short label such as ``B001 | Title``."""
        return f"{self.book_id} | {self.title}"


class Member(_StatusMixin):
    """A registered borrower of the library."""

    FIELDS = ["member_id", "name", "email", "phone", "joined_on", "status"]

    def __init__(self, member_id, name, email, phone, joined_on=None,
                 status=config.STATUS_ACTIVE):
        """Create a member; the join date defaults to today."""
        self.member_id = member_id
        self.name = name
        self.email = email
        self.phone = phone
        self.joined_on = joined_on or date.today()
        self.status = status

    def validate(self):
        """Check every field against the data constraints; return self."""
        self.name = require_text(self.name, "Name")
        self.email = validate_email(self.email)
        self.phone = validate_phone(self.phone)
        self.status = validate_status(self.status)
        if not isinstance(self.joined_on, date):
            raise ValidationError(f"{self.member_id}: invalid join date.")
        return self

    def can_borrow(self, active_loan_count):
        """Return True if the member is below the borrowing limit."""
        return self.is_active() and (
            active_loan_count < config.MAX_LOANS_PER_MEMBER)

    def matches(self, query):
        """Return True if the query appears in name, e-mail or phone."""
        query = query.strip().lower()
        haystack = " ".join([self.name, self.email, self.phone]).lower()
        return query in haystack

    def to_row(self):
        """Return the member as a dictionary ready for CSV output."""
        row = {name: getattr(self, name) for name in self.FIELDS}
        row["joined_on"] = format_iso(self.joined_on)
        return row

    @classmethod
    def from_row(cls, row):
        """Build and validate a Member from a CSV row dictionary."""
        return cls(row["member_id"], row["name"], row["email"],
                   row["phone"], parse_date(row["joined_on"]),
                   row.get("status") or config.STATUS_ACTIVE).validate()

    def __str__(self):
        """Return a short label such as ``M001 | Name``."""
        return f"{self.member_id} | {self.name}"


class Loan:
    """A record of one member borrowing one copy of one book."""

    FIELDS = ["loan_id", "book_id", "member_id", "borrowed_on",
              "due_on", "returned_on", "fine_cents"]

    def __init__(self, loan_id, book_id, member_id, borrowed_on,
                 due_on=None, returned_on=None, fine_cents=0):
        """Create a loan; the due date defaults to the standard period."""
        self.loan_id = loan_id
        self.book_id = book_id
        self.member_id = member_id
        self.borrowed_on = borrowed_on
        self.due_on = due_on or borrowed_on + timedelta(
            days=config.LOAN_PERIOD_DAYS)
        self.returned_on = returned_on
        self.fine_cents = int(fine_cents)

    @staticmethod
    def fine_for_days(days_late):
        """Return the fine in cents for a number of late days (capped)."""
        return min(max(days_late, 0) * config.FINE_PER_DAY_CENTS,
                   config.MAX_FINE_PER_LOAN_CENTS)

    def validate(self):
        """Check the dates and fine are logically consistent; return self."""
        for label, value in (("loan id", self.loan_id),
                             ("book id", self.book_id),
                             ("member id", self.member_id)):
            if not value:
                raise ValidationError(f"Loan has an empty {label}.")
        if not isinstance(self.borrowed_on, date):
            raise ValidationError(f"{self.loan_id}: invalid borrow date.")
        if self.due_on < self.borrowed_on:
            raise ValidationError(
                f"{self.loan_id}: due date is before the borrow date.")
        if self.returned_on and self.returned_on < self.borrowed_on:
            raise ValidationError(
                f"{self.loan_id}: returned before it was borrowed.")
        if not 0 <= self.fine_cents <= config.MAX_FINE_PER_LOAN_CENTS:
            raise ValidationError(
                f"{self.loan_id}: fine is outside the allowed range.")
        if not self.is_returned() and self.fine_cents:
            raise ValidationError(
                f"{self.loan_id}: an open loan cannot have a stored fine.")
        return self

    def is_returned(self):
        """Return True once the book has been handed back."""
        return self.returned_on is not None

    def days_overdue(self, today=None):
        """Return how many days late the loan is (0 if on time)."""
        today = today or date.today()
        # A returned loan is judged by its return date, not by today.
        end = self.returned_on or today
        return max((end - self.due_on).days, 0)

    def is_overdue(self, today=None):
        """Return True for an open loan that is past its due date."""
        return not self.is_returned() and self.days_overdue(today) > 0

    def duration_days(self):
        """Return days between borrowing and return (None while open)."""
        if not self.is_returned():
            return None
        return (self.returned_on - self.borrowed_on).days

    def current_fine(self, today=None):
        """Return the fine owed: stored if closed, calculated if open."""
        if self.is_returned():
            return self.fine_cents
        return self.fine_for_days(self.days_overdue(today))

    def mark_returned(self, today=None):
        """Close the loan, freeze the fine and return the fine in cents."""
        if self.is_returned():
            raise AlreadyReturnedError(
                f"Loan {self.loan_id} was already returned on "
                f"{format_iso(self.returned_on)}.")
        returned = today or date.today()
        # Check before changing anything so a refusal leaves no trace.
        if returned < self.borrowed_on:
            raise ValidationError(
                "The return date cannot be before the borrow date.")
        self.returned_on = returned
        self.fine_cents = self.fine_for_days(self.days_overdue(returned))
        return self.fine_cents

    def to_row(self):
        """Return the loan as a dictionary ready for CSV output."""
        row = {name: getattr(self, name) for name in self.FIELDS}
        for key in ("borrowed_on", "due_on", "returned_on"):
            row[key] = format_iso(row[key])
        return row

    @classmethod
    def from_row(cls, row):
        """Build and validate a Loan from a CSV row dictionary."""
        borrowed = parse_date(row["borrowed_on"])
        if borrowed is None:
            raise ValueError("borrowed_on is empty")
        due = parse_date(row["due_on"])
        if due is None:
            raise ValueError("due_on is empty")
        return cls(row["loan_id"], row["book_id"], row["member_id"],
                   borrowed, due, parse_date(row["returned_on"]),
                   row.get("fine_cents") or 0).validate()
