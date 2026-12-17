import csv
import os
import sys
import tempfile
import unittest
from datetime import date

# Make the project root importable when tests are run from anywhere.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from faniels_library import config  # noqa: E402
from faniels_library.isbn import check_digit13  # noqa: E402
from faniels_library.library import Library  # noqa: E402
from faniels_library.storage import CsvStorage  # noqa: E402

TODAY = date(2026, 11, 25)           
VALID_ISBN13 = "9780132350884"       
VALID_ISBN10 = "0132350882"          
TABLE_FILES = (config.BOOKS_FILE, config.MEMBERS_FILE, config.LOANS_FILE)


def make_isbn(number):
    """Return a checksum-valid ISBN-13 derived from an integer."""
    stem = f"978{number:09d}"
    return stem + check_digit13(stem)


class LibraryTestCase(unittest.TestCase):
    """Base class: a fresh library in a temporary folder per test."""

    def setUp(self):
        """Create temp storage, an empty library, one book and member."""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.storage = CsvStorage(self.temp.name)
        self.library = Library(self.storage)
        self._counter = 100
        self.book = self.new_book(copies=1, title="Clean Code",
                                  isbn=VALID_ISBN13)
        self.member = self.new_member("Anna Schmidt")

    def new_book(self, copies=1, title=None, isbn=None, genre="Roman"):
        """Add a book with a unique valid ISBN and return it."""
        self._counter += 1
        return self.library.add_book(
            title or f"Book {self._counter}", "Some Author",
            isbn or make_isbn(self._counter), genre, copies)

    def new_member(self, name=None):
        """Register a member with a unique e-mail and return them."""
        self._counter += 1
        return self.library.register_member(
            name or f"Member {self._counter}",
            f"user{self._counter}@example.de", "+49 30 1234567")

    def reload(self):
        """Return a second Library loaded from the files on disk."""
        fresh = Library(CsvStorage(self.temp.name))
        fresh.load()
        return fresh

    def read_files(self):
        """Return {filename: bytes} for the three data files."""
        data = {}
        for name in TABLE_FILES:
            path = self.storage.path_for(name)
            if os.path.exists(path):
                with open(path, "rb") as handle:
                    data[name] = handle.read()
        return data

    def edit_csv(self, filename, change):
        """Load a CSV, let ``change(rows)`` modify it, write it back."""
        path = self.storage.path_for(filename)
        with open(path, newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            fields, rows = reader.fieldnames, list(reader)
        change(rows)
        for row in rows:                  # allow the change to add columns
            fields += [key for key in row if key not in fields]
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    def write_raw(self, filename, content):
        """Overwrite a data file with raw text or bytes."""
        mode = "wb" if isinstance(content, bytes) else "w"
        kwargs = {} if mode == "wb" else {"encoding": "utf-8",
                                          "newline": ""}
        with open(self.storage.path_for(filename), mode, **kwargs) as fh:
            fh.write(content)

    def temp_leftovers(self):
        """Return stray .tmp/.bak/.journal files in the data folder."""
        return [n for n in os.listdir(self.temp.name)
                if n.endswith((".tmp", ".bak", ".journal"))]


def build_fixture(library, today=TODAY):
    """Fill a library with a small, well-understood scenario.

    Books:   B001 Die Verwandlung (3 copies, 2 loans in history)
             B002 Momo (1 copy, on loan)   B003 Unused (never borrowed)
    Members: M001 Anna (overdue by 12 days -> 3,00 EUR fine)
             M002 Ben (on loan, on time)   M003 Cleo (history only)
    """
    from datetime import timedelta
    with library.transaction():
        library.add_book("Die Verwandlung", "Franz Kafka",
                         make_isbn(1), "Klassiker", 3)
        library.add_book("Momo", "Michael Ende",
                         make_isbn(2), "Kinderbuch", 1)
        library.add_book("Unused", "Nobody", make_isbn(3), "Roman", 1)
        library.register_member("Anna Müller", "anna@example.de",
                                "+49 30 1111111")
        library.register_member("Ben Schneider", "ben@example.de",
                                "+49 89 2222222")
        library.register_member("Cleo Wagner", "cleo@example.de",
                                "+49 40 3333333")
        old = library.borrow_book("B001", "M003", today - timedelta(60))
        library.return_book(old.loan_id, today - timedelta(50))
        library.borrow_book("B001", "M001", today - timedelta(40))
        library.borrow_book("B002", "M002", today - timedelta(5))
    return library
