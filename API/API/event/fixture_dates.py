"""Upcoming fixture dates that never land on the extractor's Jan 1 sentinel.

2026-12-27: fuzzy-dedupe tests failed in New Year's week. Fixtures built
from ``timezone.localdate() + N`` with evening Pacific clocks stored as
Jan 1 UTC, and ``find_fuzzy_pairs`` skips those rows (``is_sentinel_date``).
The sentinel rule itself is unchanged: any Jan 1 is still the "no date"
fallback. These helpers only keep test nights off that UTC day.
"""
from datetime import datetime, time, timedelta, timezone as dt_timezone

from django.utils import timezone

from event.dedupe import is_sentinel_date

# Series / match-group fixtures look about two weeks ahead.
_WINDOW_DAYS = 21
_FIXTURE_HOURS = (0, 19, 21)


def _utc_date(aware):
    return aware.astimezone(dt_timezone.utc).date()


def _local_day_collides(day):
    """True when midnight or an evening fixture on ``day`` stores as UTC Jan 1."""
    if is_sentinel_date(day):
        return True
    for hour in _FIXTURE_HOURS:
        when = timezone.make_aware(datetime.combine(day, time(hour, 0)))
        if is_sentinel_date(_utc_date(when)):
            return True
    return False


def _clean_local_base():
    start = timezone.localdate()
    for _ in range(14):
        if all(
            not _local_day_collides(start + timedelta(days=offset))
            for offset in range(_WINDOW_DAYS + 1)
        ):
            return start
        start += timedelta(days=1)
    return start


def upcoming_local_day(days_ahead=0):
    """Local calendar day for fixtures, ``days_ahead`` after a clean window."""
    return _clean_local_base() + timedelta(days=days_ahead)


def _clean_utc_base():
    start = timezone.now()
    for _ in range(14):
        if all(
            not is_sentinel_date(_utc_date(start + timedelta(days=offset)))
            for offset in range(_WINDOW_DAYS + 1)
        ):
            return start
        start += timedelta(days=1)
    return start


def upcoming_utc_when(days_ahead=0):
    """Aware datetime ``days_ahead`` after a UTC window that skips Jan 1.

    Negative offsets stay relative to now: they are past fixtures, and
    shifting the NYE window forward would turn them into upcoming rows.
    """
    if days_ahead < 0:
        return timezone.now() + timedelta(days=days_ahead)
    return _clean_utc_base() + timedelta(days=days_ahead)
