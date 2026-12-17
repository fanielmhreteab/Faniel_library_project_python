"""Custom exception hierarchy for Faniel's Library.

Every error the program raises on purpose derives from
:class:`LibraryError`, so the user interface can catch one base class
and show a friendly message instead of crashing.
"""


class LibraryError(Exception):
    """Base class for all library-specific errors.

    Attributes:
        message: Human-readable explanation of what went wrong.
        code: Short identifier useful for logs and testing.
    """

    default_code = "LIB-000"

    def __init__(self, message, code=None):
        """Store the message and an error code."""
        super().__init__(message)
        self.message = message
        self.code = code or self.default_code

    def __str__(self):
        """Return the message prefixed with its error code."""
        return f"[{self.code}] {self.message}"

    def __repr__(self):
        """Return a developer-friendly representation."""
        return f"{type(self).__name__}({self.message!r}, {self.code!r})"

    def user_message(self):
        """Return only the message, suitable for showing in a dialog."""
        return self.message


class ValidationError(LibraryError):
    """Raised when user-supplied data is empty or badly formatted."""

    default_code = "LIB-100"


class DuplicateRecordError(LibraryError):
    """Raised when a record (e.g. an ISBN or e-mail) already exists."""

    default_code = "LIB-101"


class BookNotFoundError(LibraryError):
    """Raised when a book id does not exist in the catalogue."""

    default_code = "LIB-200"


class MemberNotFoundError(LibraryError):
    """Raised when a member id does not exist."""

    default_code = "LIB-201"


class LoanNotFoundError(LibraryError):
    """Raised when a loan id does not exist."""

    default_code = "LIB-202"


class NoCopiesAvailableError(LibraryError):
    """Raised when every copy of a book is already on loan."""

    default_code = "LIB-300"


class BorrowLimitError(LibraryError):
    """Raised when a member already holds the maximum number of books."""

    default_code = "LIB-301"


class OverdueLoansError(LibraryError):
    """Raised when a member with overdue books tries to borrow more."""

    default_code = "LIB-302"


class ActiveLoanError(LibraryError):
    """Raised when archiving a book or member that has open loans."""

    default_code = "LIB-303"


class AlreadyReturnedError(LibraryError):
    """Raised when a loan that was already closed is returned again."""

    default_code = "LIB-304"


class ReferentialIntegrityError(LibraryError):
    """Raised when deleting a record that loan history refers to."""

    default_code = "LIB-305"


class RecordStatusError(LibraryError):
    """Raised for an impossible status change, e.g. lending archived books."""

    default_code = "LIB-306"


class StorageError(LibraryError):
    """Raised when a data file cannot be read, parsed or written."""

    default_code = "LIB-400"


class DataIntegrityError(LibraryError):
    """Raised when loaded data contradicts itself (orphans, duplicates)."""

    default_code = "LIB-401"
