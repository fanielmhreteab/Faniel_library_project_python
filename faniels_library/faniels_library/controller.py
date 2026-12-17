"""Controller: the layer between the GUI and the business logic.

The GUI never calls :class:`~faniels_library.library.Library` directly.
Instead it asks the :class:`LibraryController` for *display-ready* data
(table rows, chart points, formatted money) and sends user actions to
it.  Every action returns an :class:`ActionResult` so the interface can
simply show ``result.message`` without knowing which rule was broken.
"""

from collections import namedtuple
from datetime import date

from .exceptions import LibraryError, ValidationError
from .formatting import (format_date, format_days, format_money,
                         format_percent, month_label)
from .reports import ReportService

# One row of a table: tree item id, tuple of cell texts, style tags.
TableRow = namedtuple("TableRow", "iid values tags")

LOAN_FILTERS = ("active", "overdue", "all")


class ActionResult:
    """Outcome of a user action: success flag, message and payload."""

    def __init__(self, ok, message, data=None):
        """Store whether the action worked and what to tell the user."""
        self.ok = ok
        self.message = message
        self.data = data

    @classmethod
    def success(cls, message, data=None):
        """Create a successful result."""
        return cls(True, message, data)

    @classmethod
    def failure(cls, message):
        """Create a failed result carrying the reason."""
        return cls(False, message)

    def __bool__(self):
        """Allow ``if result:`` to mean 'the action succeeded'."""
        return self.ok

    def __repr__(self):
        """Return a debugging representation."""
        return f"ActionResult(ok={self.ok}, message={self.message!r})"


class LibraryController:
    """Translate between GUI requests and Library / report operations."""

    def __init__(self, library, clock=date.today):
        """Create a controller; ``clock`` can be replaced in tests."""
        self.library = library
        self.reports = ReportService(library)
        self._clock = clock

    def today(self):
        """Return today's date according to the controller's clock."""
        return self._clock()

    
    @staticmethod
    def parse_choice(label):
        """Extract the id from a drop-down label like ``B001 | Title``."""
        identifier = (label or "").split(" | ")[0].strip()
        if not identifier:
            raise ValidationError("Please make a selection first.")
        return identifier

    def _attempt(self, action, describe):
        """Run ``action``; wrap the outcome in an ActionResult.

        ``describe`` turns the action's return value into the success
        message.  Expected problems (LibraryError) become failures.
        """
        try:
            outcome = action()
        except LibraryError as error:
            return ActionResult.failure(error.user_message())
        return ActionResult.success(describe(outcome), outcome)

    
    # Books
   
    def book_rows(self, query="", available_only=False,
                  include_archived=False):
        """Return table rows for the catalogue screen."""
        rows = []
        for book in self.library.search_books(
                query, available_only, include_archived):
            if not book.is_active():
                tags = ("archived",)
            elif not book.is_available():
                tags = ("unavailable",)
            else:
                tags = ()
            rows.append(TableRow(book.book_id, (
                book.book_id, book.title, book.author, book.isbn,
                book.genre,
                f"{book.available_copies} / {book.total_copies}",
                book.status.capitalize()), tags))
        return rows

    def add_book(self, title, author, isbn, genre, copies):
        """Add a book and report the outcome."""
        return self._attempt(
            lambda: self.library.add_book(title, author, isbn, genre,
                                          copies),
            lambda b: f"Added '{b.title}' as {b.book_id}.")

    def update_copies(self, book_id, copies):
        """Change the number of copies owned."""
        return self._attempt(
            lambda: self.library.set_total_copies(book_id, copies),
            lambda b: f"'{b.title}' now has {b.total_copies} copies.")

    def toggle_book_archive(self, book_id):
        """Archive an active book, or restore an archived one."""
        def action():
            book = self.library.get_book(book_id)
            if book.is_active():
                return self.library.archive_book(book_id)
            return self.library.restore_book(book_id)
        return self._attempt(action, lambda b: (
            f"'{b.title}' is now {b.status}."))

    def delete_book(self, book_id):
        """Permanently delete a never-borrowed book."""
        return self._attempt(
            lambda: self.library.delete_book(book_id),
            lambda b: f"Deleted '{b.title}'.")

    def book_title(self, book_id):
        """Return a book's title (used in confirmation dialogs)."""
        return self.library.get_book(book_id).title

    
    # Members
    
    def member_rows(self, query="", include_archived=False):
        """Return table rows for the membership screen."""
        rows = []
        for member in self.library.search_members(query, include_archived):
            held = len(self.library.loans_for_member(
                member.member_id, open_only=True))
            tags = () if member.is_active() else ("archived",)
            rows.append(TableRow(member.member_id, (
                member.member_id, member.name, member.email, member.phone,
                format_date(member.joined_on), held,
                member.status.capitalize()), tags))
        return rows

    def register_member(self, name, email, phone):
        """Register a member and report the outcome."""
        return self._attempt(
            lambda: self.library.register_member(name, email, phone),
            lambda m: f"Registered {m.name} as {m.member_id}.")

    def toggle_member_archive(self, member_id):
        """Archive an active member, or restore an archived one."""
        def action():
            member = self.library.get_member(member_id)
            if member.is_active():
                return self.library.archive_member(member_id)
            return self.library.restore_member(member_id)
        return self._attempt(action, lambda m: (
            f"{m.name} is now {m.status}."))

    def delete_member(self, member_id):
        """Permanently delete a member who never borrowed."""
        return self._attempt(
            lambda: self.library.delete_member(member_id),
            lambda m: f"Deleted member {m.name}.")

    def member_name(self, member_id):
        """Return a member's name (used in confirmation dialogs)."""
        return self.library.get_member(member_id).name

    
    # Circulation
    
    def member_choices(self):
        """Return drop-down labels for active members."""
        return [str(m) for m in self.library.members if m.is_active()]

    def book_choices(self):
        """Return drop-down labels for books that can be lent now."""
        return [str(b) for b in self.library.books if b.is_available()]

    def loan_rows(self, mode="active"):
        """Return table rows for loans: 'active', 'overdue' or 'all'."""
        if mode not in LOAN_FILTERS:
            raise ValueError(f"Unknown loan filter '{mode}'.")
        today = self.today()
        loans = {"active": self.library.active_loans,
                 "overdue": lambda: self.library.overdue_loans(today),
                 "all": lambda: self.library.loans}[mode]()
        rows = []
        for loan in reversed(loans):
            if loan.is_returned():
                status, tags = "Returned", ("returned",)
            elif loan.is_overdue(today):
                status = f"Overdue {loan.days_overdue(today)}d"
                tags = ("overdue",)
            else:
                status, tags = "On loan", ()
            fine = loan.current_fine(today)
            rows.append(TableRow(loan.loan_id, (
                loan.loan_id, self.library.get_book(loan.book_id).title,
                self.library.get_member(loan.member_id).name,
                format_date(loan.borrowed_on), format_date(loan.due_on),
                format_date(loan.returned_on), status,
                format_money(fine) if fine else "-"), tags))
        return rows

    def lend(self, member_label, book_label):
        """Lend the book and member chosen in the drop-downs."""
        def action():
            member_id = self.parse_choice(member_label)
            book_id = self.parse_choice(book_label)
            return self.library.borrow_book(book_id, member_id,
                                            self.today())
        return self._attempt(action, lambda loan: (
            f"Loan {loan.loan_id} created - due back on "
            f"{format_date(loan.due_on)}."))

    def return_loan(self, loan_id):
        """Return a loan; the result's data is the fine in cents."""
        def describe(fine):
            if fine:
                return (f"Loan {loan_id} returned late. "
                        f"Fine: {format_money(fine)}.")
            return f"Loan {loan_id} returned on time. No fine."
        return self._attempt(
            lambda: self.library.return_book(loan_id, self.today()),
            describe)

    
    # Dashboard
    
    def dashboard_cards(self):
        """Return ``(key, caption, text, is_alert)`` tuples for the cards."""
        stats = self.library.statistics(self.today())
        return [
            ("titles", "Titles", str(stats["titles"]), False),
            ("copies", "Total copies", str(stats["copies"]), False),
            ("available", "On the shelf", str(stats["available"]), False),
            ("members", "Members", str(stats["members"]), False),
            ("active_loans", "Books on loan",
             str(stats["active_loans"]), False),
            ("overdue", "Overdue", str(stats["overdue"]),
             stats["overdue"] > 0),
            ("fines", "Fines due", format_money(stats["fines"]),
             stats["fines"] > 0),
        ]

    def archive_note(self):
        """Return a sentence describing archived (hidden) records."""
        stats = self.library.statistics(self.today())
        return (f"Archived titles: {stats['archived_books']}  \u2022  "
                f"archived members: {stats['archived_members']}  "
                "(kept so loan history stays complete)")

    def genre_points(self):
        """Return ``[(genre, active_titles)]`` for the genre chart."""
        return sorted(self.library.genre_counts().items(),
                      key=lambda pair: (-pair[1], pair[0]))

    def overdue_rows(self):
        """Return rows for the dashboard's overdue list."""
        rows = []
        for item in self.reports.overdue_rows(self.today()):
            rows.append(TableRow(item["loan_id"], (
                item["book"], item["member"], item["days_overdue"],
                format_money(item["fine_cents"])), ("overdue",)))
        return rows

    
    # Reports
    
    def top_book_rows(self, limit=8):
        """Return rows for the 'most borrowed books' table."""
        return [TableRow(item["book_id"], (
            rank, item["title"], item["author"], item["loans"]), ())
            for rank, item in enumerate(self.reports.top_books(limit), 1)]

    def top_member_rows(self, limit=8):
        """Return rows for the 'most active members' table."""
        return [TableRow(item["member_id"], (
            rank, item["name"], item["loans"]), ())
            for rank, item in enumerate(self.reports.top_members(limit), 1)]

    def trend_points(self):
        """Return ``[(month label, loans)]`` for the trend chart."""
        return [(month_label(key), count) for key, count in
                self.reports.monthly_trend(today=self.today())]

    def genre_loan_points(self):
        """Return ``[(genre, loans)]`` for the popularity chart."""
        return self.reports.genre_popularity()

    def summary_lines(self):
        """Return ``(caption, text)`` pairs for the report summary strip."""
        data = self.reports.summary(self.today())
        return [
            ("Loans in total", str(data["total_loans"])),
            ("Average loan length", format_days(data["average_loan_days"])),
            ("Returned late", format_percent(data["late_return_rate"])),
            ("Fines collected", format_money(data["fines_collected"])),
            ("Fines outstanding", format_money(data["fines_outstanding"])),
            ("Titles never borrowed", str(data["dormant_titles"])),
        ]

    def export_reports(self):
        """Write all reports as CSV files; data = list of file paths."""
        today = self.today()
        stamp = today.isoformat()
        storage = self.library.storage
        jobs = [
            (f"report_overdue_{stamp}.csv",
             ["loan_id", "book", "member", "due_on", "days_overdue",
              "fine_cents"], self.reports.overdue_rows(today)),
            (f"report_top_books_{stamp}.csv",
             ["book_id", "title", "author", "loans"],
             self.reports.top_books(limit=1000)),
            (f"report_top_members_{stamp}.csv",
             ["member_id", "name", "loans"],
             self.reports.top_members(limit=1000)),
            (f"report_monthly_trend_{stamp}.csv", ["month", "loans"],
             [{"month": m, "loans": n}
              for m, n in self.reports.monthly_trend(today=today)]),
            (f"report_never_borrowed_{stamp}.csv",
             ["book_id", "title", "author"],
             [{"book_id": b.book_id, "title": b.title, "author": b.author}
              for b in self.reports.dormant_books()]),
        ]

        def action():
            return [storage.export_report(name, fields, rows)
                    for name, fields, rows in jobs]
        return self._attempt(action, lambda paths: (
            f"Exported {len(paths)} report files to {storage.data_dir}."))
