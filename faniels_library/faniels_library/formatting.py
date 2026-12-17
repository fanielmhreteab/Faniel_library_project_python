"""Display helpers: German-style money, dates and sortable values.

Nothing here touches stored data; these functions only turn values into
text for the screen, and turn that text back into sort keys.
"""

import re
from datetime import datetime

from . import config

# German month abbreviations (independent of the operating-system locale).
GERMAN_MONTHS = ("Jan", "Feb", "Mär", "Apr", "Mai", "Jun",
                 "Jul", "Aug", "Sep", "Okt", "Nov", "Dez")

_DATE_TEXT = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")


def format_money(cents):
    """Format integer cents the German way, e.g. ``1.234,50 €``."""
    sign = "-" if cents < 0 else ""
    euros, rest = divmod(abs(int(cents)), 100)
    grouped = f"{euros:,}".replace(",", ".")
    return f"{sign}{grouped},{rest:02d} {config.CURRENCY_SYMBOL}"


def format_date(value):
    """Format a ``date`` as dd.mm.yyyy; return '' for None."""
    return value.strftime(config.DISPLAY_DATE_FORMAT) if value else ""


def format_percent(rate):
    """Format a 0-1 rate as ``12 %``; return 'n/a' when unknown."""
    return "n/a" if rate is None else f"{rate * 100:.0f} %"


def format_days(days):
    """Format an average number of days; return 'n/a' when unknown."""
    return "n/a" if days is None else f"{days:.1f} days"


def month_label(year_month):
    """Turn ``'2026-03'`` into ``'Mär 2026'``."""
    year, month = year_month.split("-")
    return f"{GERMAN_MONTHS[int(month) - 1]} {year}"


def display_sort_key(text):
    """Return a key that sorts displayed table text sensibly.

    Dates sort chronologically, money and counts numerically (also
    ``'3 / 5'`` style cells by their first number) and everything else
    alphabetically after the numbers.
    """
    text = (text or "").strip()
    match = _DATE_TEXT.match(text)
    if match:
        day, month, year = (int(part) for part in match.groups())
        try:
            return (0, float(datetime(year, month, day).toordinal()), "")
        except ValueError:
            pass
    number = text.replace(config.CURRENCY_SYMBOL, "").replace("%", "")
    number = number.split("/")[0].strip().replace(".", "")
    number = number.replace(",", ".")
    try:
        return (0, float(number), "")
    except ValueError:
        return (1, 0.0, text.lower())
