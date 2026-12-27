"""Fixture dates must stay off UTC Jan 1 on every calendar day.

find_fuzzy_pairs skips the extractor's Jan 1 sentinel. Evening Pacific
clocks store as the next UTC day, so local Dec 31 nights and local Jan 1
midnights collided in New Year's week (2026-12-27).
"""
from datetime import datetime, time, timedelta, timezone as dt_timezone
from unittest import mock

from django.test import SimpleTestCase
from django.utils import timezone

from event.dedupe import is_sentinel_date
from event.fixture_dates import upcoming_local_day, upcoming_utc_when


def _utc_date(aware):
    return aware.astimezone(dt_timezone.utc).date()


class FixtureDateHelperTests(SimpleTestCase):
    def _assert_local_day_clear(self, day):
        self.assertFalse(is_sentinel_date(day))
        for hour in (0, 19, 21):
            when = timezone.make_aware(datetime.combine(day, time(hour, 0)))
            self.assertFalse(
                is_sentinel_date(_utc_date(when)),
                'local %s %02d:00 stored as UTC %s' % (day, hour, _utc_date(when)),
            )

    def test_nye_week_local_days_avoid_utc_jan_1(self):
        for frozen in (
            datetime(2026, 12, 25, 20, 0, tzinfo=dt_timezone.utc),
            datetime(2026, 12, 26, 20, 0, tzinfo=dt_timezone.utc),
            datetime(2026, 12, 27, 4, 0, tzinfo=dt_timezone.utc),
            datetime(2026, 12, 31, 20, 0, tzinfo=dt_timezone.utc),
            datetime(2027, 1, 1, 8, 0, tzinfo=dt_timezone.utc),
        ):
            with mock.patch('django.utils.timezone.now', return_value=frozen):
                for ahead in (2, 3, 4, 5, 6, 7):
                    self._assert_local_day_clear(upcoming_local_day(ahead))
                    when = upcoming_utc_when(ahead)
                    self.assertFalse(is_sentinel_date(_utc_date(when)))

    def test_ordinary_week_keeps_the_requested_offset(self):
        frozen = datetime(2026, 6, 15, 20, 0, tzinfo=dt_timezone.utc)
        with mock.patch('django.utils.timezone.now', return_value=frozen):
            self.assertEqual(
                upcoming_local_day(5),
                timezone.localdate() + timedelta(days=5),
            )
            self.assertEqual(
                upcoming_utc_when(5),
                frozen + timedelta(days=5),
            )
