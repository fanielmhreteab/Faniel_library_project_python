"""Analytical reports for Faniel's Library.

:class:`ReportService` only *reads* the library.  It answers questions
such as "which books are borrowed most?", "how is borrowing developing
month by month?" and "which titles never leave the shelf?".  Every
method returns plain Python data so it can be shown on screen, exported
to CSV or unit-tested.
"""

from datetime import date

from . import config


class ReportService:
    """Compute borrowing statistics from a Library's loan history."""

    def __init__(self, library):
        """Remember the library whose data will be analysed."""
        self.library = library

    def loan_counts_by_book(self):
        """Return a dict mapping book id to how often it was borrowed."""
        counts = {}
        for loan in self.library.loans:
            counts[loan.book_id] = counts.get(loan.book_id, 0) + 1
        return counts

    def top_books(self, limit=5):
        """Return the most borrowed books, most popular first.

        Ties are broken alphabetically so the order is deterministic.
        Archived books are included: they were popular once, too.
        """
        counts = self.loan_counts_by_book()
        ranked = sorted(
            (book for book in self.library.books if book.book_id in counts),
            key=lambda book: (-counts[book.book_id], book.title.lower()))
        return [{"book_id": b.book_id, "title": b.title,
                 "author": b.author, "loans": counts[b.book_id]}
                for b in ranked[:limit]]

    def top_members(self, limit=5):
        """Return the members who borrowed most, busiest first."""
        counts = {}
        for loan in self.library.loans:
            counts[loan.member_id] = counts.get(loan.member_id, 0) + 1
        ranked = sorted(
            (m for m in self.library.members if m.member_id in counts),
            key=lambda member: (-counts[member.member_id],
                                member.name.lower()))
        return [{"member_id": m.member_id, "name": m.name,
                 "loans": counts[m.member_id]} for m in ranked[:limit]]

    def monthly_trend(self, months=config.TREND_MONTHS, today=None):
        """Return ``[(YYYY-MM, loans_started), ...]`` oldest first.

        Months without any loan are included with a count of zero so
        the trend has no gaps.
        """
        today = today or date.today()
        year, month = today.year, today.month
        labels = []
        for _ in range(months):
            labels.append(f"{year:04d}-{month:02d}")
            month -= 1
            if month == 0:
                year, month = year - 1, 12
        labels.reverse()
        counts = dict.fromkeys(labels, 0)
        for loan in self.library.loans:
            key = loan.borrowed_on.strftime("%Y-%m")
            if key in counts:
                counts[key] += 1
        return [(label, counts[label]) for label in labels]

    def genre_popularity(self):
        """Return ``[(genre, loans), ...]`` sorted by loans, highest first."""
        genre_of = {b.book_id: b.genre for b in self.library.books}
        counts = {}
        for loan in self.library.loans:
            genre = genre_of.get(loan.book_id)
            if genre:
                counts[genre] = counts.get(genre, 0) + 1
        return sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))

    def dormant_books(self):
        """Return active books that have never been borrowed."""
        counts = self.loan_counts_by_book()
        return [b for b in self.library.books
                if b.is_active() and b.book_id not in counts]

    def average_loan_days(self):
        """Return the mean loan length in days (None without history)."""
        durations = [loan.duration_days() for loan in self.library.loans
                     if loan.is_returned()]
        return sum(durations) / len(durations) if durations else None

    def late_return_rate(self):
        """Return the share (0-1) of returned loans that were late."""
        returned = [x for x in self.library.loans if x.is_returned()]
        if not returned:
            return None
        late = sum(1 for x in returned if x.days_overdue() > 0)
        return late / len(returned)

    def fines_summary(self, today=None):
        """Return fines already collected and still outstanding (cents)."""
        collected = sum(x.fine_cents for x in self.library.loans
                        if x.is_returned())
        return {"collected": collected,
                "outstanding": self.library.total_outstanding_fines(today)}

    def overdue_rows(self, today=None):
        """Return one dictionary per overdue loan, for display or CSV."""
        today = today or date.today()
        rows = []
        for loan in self.library.overdue_loans(today):
            rows.append({
                "loan_id": loan.loan_id,
                "book": self.library.get_book(loan.book_id).title,
                "member": self.library.get_member(loan.member_id).name,
                "due_on": loan.due_on.isoformat(),
                "days_overdue": loan.days_overdue(today),
                "fine_cents": loan.current_fine(today),
            })
        return rows

    def summary(self, today=None):
        """Return the headline numbers of the report page."""
        fines = self.fines_summary(today)
        return {
            "total_loans": len(self.library.loans),
            "average_loan_days": self.average_loan_days(),
            "late_return_rate": self.late_return_rate(),
            "fines_collected": fines["collected"],
            "fines_outstanding": fines["outstanding"],
            "dormant_titles": len(self.dormant_books()),
        }
