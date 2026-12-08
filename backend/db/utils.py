"""
Shared utilities for the Interview Agent backend.

Provides ``utcnow()`` — a drop-in replacement for the deprecated
``datetime.utcnow()`` — that returns a tz-naive datetime representing the
current UTC time.  Keeps the same semantics (naive = UTC) so no schema or
comparison logic changes are needed.
"""

from datetime import datetime, timezone


def utcnow() -> datetime:
    """Return a tz-naive datetime representing the current UTC time.

    .. code-block:: python

        now = utcnow()                          # replaces datetime.utcnow()
        created_at = Column(DateTime, default=utcnow)  # replaces default=datetime.utcnow
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)
