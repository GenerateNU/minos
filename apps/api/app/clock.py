"""The current time, as a dependency so tests can set it."""

from datetime import UTC, datetime


def now() -> datetime:
    """Return the current time.

    Returns:
        The current time in UTC.
    """
    return datetime.now(UTC)
