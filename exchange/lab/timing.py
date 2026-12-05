"""Helpers for replay timestamps.

Order workbooks are written in *wall-clock* time: ``09:15:00`` means nine
fifteen in the session, not a moment tied to a server timezone.  Python's
``datetime.timestamp()`` would attach the operating system's local timezone,
which shifts every displayed clock when the server and the browser disagree.

To keep a session reproducible on any machine we treat a naive workbook
timestamp as if it were UTC.  The replay page then formats those epochs with
``Date.getUTC*`` so the clock always shows exactly what the workbook says.
"""

from __future__ import annotations

from datetime import datetime, timezone


def wall_clock_ms(value: datetime) -> int:
    """Return the workbook wall-clock time as a stable epoch in milliseconds."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return int(value.timestamp() * 1000)


def aware_utc(value: datetime) -> datetime:
    """Make a naive workbook datetime timezone-aware without shifting it.

    The database stores this value as UTC.  Because the original components
    are preserved, exported Excel files still show the same wall clock.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
