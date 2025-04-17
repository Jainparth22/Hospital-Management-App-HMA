# backend/utils_conflict.py
from datetime import datetime, date, time, timedelta

def _to_date(d):
    """Accept date or datetime and return a date. Return None on bad input."""
    if d is None:
        return None
    if isinstance(d, date) and not isinstance(d, datetime):
        return d
    if isinstance(d, datetime):
        return d.date()
    return None

def _to_timeobj(t):
    """Accept a time object or 'HH:MM' string and return a time object. Return None on bad input."""
    if t is None:
        return None
    if isinstance(t, time):
        return t
    if isinstance(t, datetime):
        return t.time()
    if isinstance(t, str):
        try:
            return datetime.strptime(t.strip(), "%H:%M").time()
        except Exception:
            return None
    return None

def to_minutes(t):
    """Return minutes-from-midnight for a time object. Returns None for invalid input."""
    if t is None:
        return None
    return t.hour * 60 + t.minute

def overlaps(date1, start_time1, date2, start_time2, duration_minutes=30, other_duration=30):
    """
    Return True if two appointments overlap in time on the same calendar date.
    - Exact-touching intervals (end == start) are NOT considered overlapping.
    - Accepts date/dateTime for date arguments and time/timeString for start times.
    - Defensive: invalid inputs return False (no overlap).
    """
    d1 = _to_date(date1)
    d2 = _to_date(date2)
    if d1 is None or d2 is None:
        return False
    if d1 != d2:
        return False

    t1 = _to_timeobj(start_time1)
    t2 = _to_timeobj(start_time2)
    if t1 is None or t2 is None:
        return False

    try:
        a_start = to_minutes(t1)
        a_end = a_start + int(duration_minutes)
        b_start = to_minutes(t2)
        b_end = b_start + int(other_duration)
    except Exception:
        return False

    # defensive: negative-duration makes no sense -> treat as no-overlap
    if a_end <= a_start or b_end <= b_start:
        return False

    # overlap if intervals intersect (strict). Touching endpoints (a_end == b_start) -> False
    return (a_start < b_end) and (b_start < a_end)
