"""Demo data for the case study of Faniel's Library."""

import random
from datetime import date, timedelta

# (title, author, isbn, genre, copies, popularity weight)
BOOKS = [
    ("Die Verwandlung", "Franz Kafka", "9783150099001", "Klassiker", 3, 9),
    ("Faust I", "Johann Wolfgang von Goethe", "9783150000014",
     "Klassiker", 3, 6),
    ("Siddhartha", "Hermann Hesse", "9783518515150", "Klassiker", 2, 5),
    ("Der Steppenwolf", "Hermann Hesse", "9783518515167",
     "Klassiker", 2, 3),
    ("Effi Briest", "Theodor Fontane", "9783150002001", "Klassiker", 1, 2),
    ("Momo", "Michael Ende", "9783522753227", "Kinderbuch", 3, 8),
    ("Das Parfum", "Patrick Süskind", "9783257228007", "Roman", 2, 7),
    ("Im Westen nichts Neues", "Erich Maria Remarque", "9783462004007",
     "Roman", 2, 6),
    ("Die Vermessung der Welt", "Daniel Kehlmann", "9783499951046",
     "Roman", 2, 5),
    ("Der Vorleser", "Bernhard Schlink", "9783257230000", "Roman", 2, 4),
    ("Tschick", "Wolfgang Herrndorf", "9783499991004", "Roman", 3, 9),
    ("Clean Code", "Robert C. Martin", "9780132350884",
     "Informatik", 2, 4),
    ("Algorithmen und Datenstrukturen", "Ottmann, Widmayer",
     "9783642628009", "Informatik", 1, 2),
    ("Kurze Antworten auf große Fragen", "Stephen Hawking",
     "9783608988000", "Sachbuch", 2, 5),
    ("Eine kurze Geschichte der Menschheit", "Yuval Noah Harari",
     "9783421283009", "Sachbuch", 2, 6),
    ("Die Blechtrommel", "Günter Grass", "9783423120005", "Roman", 1, 3),
]

# (name, e-mail, phone, weight = how often the member borrows)
MEMBERS = [
    ("Lena Müller", "lena.mueller@example.de", "+49 30 1234567", 8),
    ("Jonas Schneider", "jonas.schneider@example.de", "+49 89 2345678", 6),
    ("Sophie Wagner", "sophie.wagner@example.de", "+49 40 3456789", 5),
    ("Maximilian Fischer", "max.fischer@example.de", "+49 221 4567890", 4),
    ("Hannah Becker", "hannah.becker@example.de", "+49 69 5678901", 6),
    ("Felix Hoffmann", "felix.hoffmann@example.de", "+49 711 6789012", 3),
    ("Mia Schäfer", "mia.schaefer@example.de", "+49 351 7890123", 5),
    ("Paul Koch", "paul.koch@example.de", "+49 341 8901234", 2),
]

HISTORY_LOANS = 70          # completed loans spread over ~6 months
HISTORY_DAYS = 170          # how far back the history reaches
SEED = 2026                 # fixed so the demo data is reproducible


def _plan_history(rng, today):
    """Return a chronological list of (book_no, member_no, start, end)."""
    book_weights = [record[5] for record in BOOKS]
    member_weights = [record[3] for record in MEMBERS]
    plan = []
    for _ in range(HISTORY_LOANS):
        start = today - timedelta(days=rng.randint(20, HISTORY_DAYS))
        # Most readers keep a book 10-27 days, some are late.
        length = rng.choice([10, 14, 18, 21, 24, 27, 27, 33, 38])
        end = min(start + timedelta(days=length), today - timedelta(days=2))
        plan.append((rng.choices(range(len(BOOKS)), book_weights)[0],
                     rng.choices(range(len(MEMBERS)), member_weights)[0],
                     start, end))
    return sorted(plan, key=lambda item: item[2])


def populate(library, today=None):
    """Fill an empty library with demo books, members and loans.

    Everything runs in one transaction, so the CSV files are written
    only once, at the end.
    """
    today = today or date.today()
    rng = random.Random(SEED)
    with library.transaction():
        books = [library.add_book(*record[:5]) for record in BOOKS]
        members = [library.register_member(
            *record[:3], joined_on=today - timedelta(days=200))
            for record in MEMBERS]
        for book_no, member_no, start, end in _plan_history(rng, today):
            loan = library.borrow_book(
                books[book_no].book_id, members[member_no].member_id, start)
            library.return_book(loan.loan_id, end)
        # (member index, book index, days ago): two overdue, three current
        for member_no, book_no, days_ago in ((0, 0, 40), (2, 13, 33),
                                             (1, 5, 6), (4, 10, 4),
                                             (6, 14, 2)):
            library.borrow_book(books[book_no].book_id,
                                members[member_no].member_id,
                                today - timedelta(days=days_ago))
        # Demonstrate archiving: a member who moved away and a withdrawn
        # title - both keep their loan history.
        library.archive_member(members[7].member_id)
        library.archive_book(books[15].book_id)


def reset_demo(library):
    """Discard current contents and rebuild the demo data set."""
    with library.transaction():
        library.books, library.members, library.loans = [], [], []
        populate(library)
