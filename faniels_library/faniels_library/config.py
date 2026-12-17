"""Central configuration constants for Faniel's Library.

Keeping every tunable rule in one module means the library policy
(loan length, fines, limits) can be changed without touching any of the
business logic.  Money is always handled as whole *cents* (integers) to
avoid floating-point rounding errors; it is only turned into text such
as ``1,50 €`` when it is displayed.
"""

# Name and tagline shown in the window title and header.
LIBRARY_NAME = "Faniel's Library"
LIBRARY_TAGLINE = "Public lending library"

# Lending policy (typical for German municipal libraries: four weeks).
LOAN_PERIOD_DAYS = 28
MAX_LOANS_PER_MEMBER = 5

# Fines are stored in cents.  25 cents per day, capped per loan.
FINE_PER_DAY_CENTS = 25
MAX_FINE_PER_LOAN_CENTS = 1500
CURRENCY_SYMBOL = "€"

# Data constraints enforced on input *and* when files are loaded.
MIN_COPIES = 1
MAX_COPIES_PER_TITLE = 50
MAX_TEXT_LENGTH = 150

# Record life-cycle: records are archived, not erased, once they have
# been used, so loan history always keeps pointing at real records.
STATUS_ACTIVE = "active"
STATUS_ARCHIVED = "archived"
VALID_STATUSES = (STATUS_ACTIVE, STATUS_ARCHIVED)

# Dates are stored as ISO 8601 and shown in the format (dd.mm.yyyy).
DATE_FORMAT = "%Y-%m-%d"
DISPLAY_DATE_FORMAT = "%d.%m.%Y"

# Number of months shown in the borrowing-trend report.
TREND_MONTHS = 6

# Names of the CSV data files inside the data directory.
BOOKS_FILE = "books.csv"
MEMBERS_FILE = "members.csv"
LOANS_FILE = "loans.csv"
