"""Reusable input validators shared by the models and the Library.

Each function returns the cleaned value or raises
:class:`~faniels_library.exceptions.ValidationError` with a message that
is safe to show directly to the user.
"""

import re
import unicodedata

from . import config
from .exceptions import ValidationError

# local-part@domain.tld : ASCII only, no spaces, TLD of 2+ letters.
_EMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")
_PHONE_PATTERN = re.compile(r"^\+?[0-9 ()/.-]+$")


def require_text(value, label, max_length=config.MAX_TEXT_LENGTH):
    """Return stripped text; reject empty, too long or control chars."""
    if value is None:
        raise ValidationError(f"{label} cannot be empty.")
    if not isinstance(value, str):
        raise ValidationError(f"{label} must be text.")
    text = " ".join(value.split())          # trim + collapse whitespace
    if not text:
        raise ValidationError(f"{label} cannot be empty.")
    if len(text) > max_length:
        raise ValidationError(
            f"{label} is too long (maximum {max_length} characters).")
    if any(unicodedata.category(ch).startswith("C") for ch in text):
        raise ValidationError(f"{label} contains invalid characters.")
    return text


def validate_email(value):
    """Return the e-mail in lower case or raise ValidationError."""
    email = require_text(value, "E-mail", 254).lower()
    local = email.split("@")[0]
    if (not _EMAIL_PATTERN.match(email) or ".." in email
            or len(local) > 64 or local.startswith(".")
            or local.endswith(".")):
        raise ValidationError("Please enter a valid e-mail address.")
    return email


def validate_phone(value):
    """Return the phone number if it has 7-15 digits and sane symbols."""
    phone = require_text(value, "Phone", 30)
    digits = sum(ch.isdigit() for ch in phone)
    if not _PHONE_PATTERN.match(phone) or not 7 <= digits <= 15:
        raise ValidationError(
            "Phone must contain 7-15 digits (+, spaces, - ( ) / allowed).")
    return phone


def validate_copies(value):
    """Return the number of copies as an int within the allowed range."""
    if isinstance(value, bool):
        raise ValidationError("Copies must be a whole number.")
    try:
        # int() accepts "3" and " 3 " but rightly rejects "3.5" and "".
        copies = int(value)
    except (TypeError, ValueError):
        raise ValidationError("Copies must be a whole number.")
    if isinstance(value, float) and value != copies:
        raise ValidationError("Copies must be a whole number.")
    if not config.MIN_COPIES <= copies <= config.MAX_COPIES_PER_TITLE:
        raise ValidationError(
            f"Copies must be between {config.MIN_COPIES} and "
            f"{config.MAX_COPIES_PER_TITLE}.")
    return copies


def validate_status(value):
    """Return the status if it is 'active' or 'archived'."""
    status = (value or "").strip().lower()
    if status not in config.VALID_STATUSES:
        raise ValidationError(f"Unknown record status '{value}'.")
    return status
