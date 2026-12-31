"""City-page date feeds use that city's 5 AM floor (owner 2026-12-31).

Flyer dates stay stored as Pacific midnight. Day bounds stay in the storage
zone. Only the clock that decides "today" and whether it is before 5 AM
follows the city on the page.
"""
from datetime import datetime, time, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import TestCase
from datetime import timezone as dt_timezone

from django.utils import timezone

from c_admin.city_registry import create_served_city
from event.models import Event, Venue
from event.views import (
    event_clock_hide_after,
    feed_visibility_floor,
    local_day_bounds,
)

LA = ZoneInfo('America/Los_Angeles')
TOKYO = ZoneInfo('Asia/Tokyo')


def _freeze_utc(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=dt_timezone.utc)


def _pacific_midnight(day):
    return timezone.make_aware(datetime.combine(day, time(0, 0)))


class CityFeedFloorTests(TestCase):
    def setUp(self):
        create_served_city('Tokyo', center_lat=35.68, center_lng=139.76)
        create_served_city(
            'Los Angeles Metro',
            center_lat=34.0522,
            center_lng=-118.2437,
        )

    def test_local_day_bounds_stay_pacific_midnight(self):
        day = datetime(2026, 11, 18).date()
        start, end = local_day_bounds(day)
        self.assertEqual(start, _pacific_midnight(day))
        self.assertEqual(end, _pacific_midnight(day + timedelta(days=1)))

    def test_tokyo_floor_uses_tokyo_hour_not_pacific(self):
        # 2026-11-18 11:00 UTC = Tokyo 20:00 (past 5 AM) and LA 03:00
        # (still overnight). Tokyo floor is Tokyo today; Pacific floor is
        # still yesterday.
        frozen = _freeze_utc(2026, 11, 18, 11, 0)
        tokyo_today = datetime(2026, 11, 18).date()
        la_yesterday = datetime(2026, 11, 17).date()
        with mock.patch('django.utils.timezone.now', return_value=frozen):
            tokyo_floor = feed_visibility_floor(city='Tokyo')
            pacific_floor = feed_visibility_floor()
        tokyo_expected, _ = local_day_bounds(tokyo_today)
        pacific_expected, _ = local_day_bounds(la_yesterday)
        self.assertEqual(tokyo_floor, tokyo_expected)
        self.assertEqual(pacific_floor, pacific_expected)
        self.assertNotEqual(tokyo_floor, pacific_floor)

    def test_tokyo_day_feed_hides_yesterday_after_tokyo_5am(self):
        yesterday = datetime(2026, 11, 17).date()
        Event.objects.create(
            name='tokyo prior night',
            artist='A',
            start_date=_pacific_midnight(yesterday),
            forLocation='Tokyo',
            is_duplicate=False,
            suppressed=False,
            is_event=True,
            venue=Venue.objects.create(address='somewhere'),
        )
        frozen = _freeze_utc(2026, 11, 18, 11, 0)
        with mock.patch('django.utils.timezone.now', return_value=frozen):
            tokyo = self.client.get(
                '/v1/event/date/',
                {'date': yesterday.strftime('%Y-%m-%d'), 'city': 'Tokyo'},
            )
            bare = self.client.get(
                '/v1/event/date/',
                {'date': yesterday.strftime('%Y-%m-%d')},
            )
        self.assertEqual(tokyo.status_code, 200)
        self.assertEqual(bare.status_code, 200)
        tokyo_names = {e['name'] for e in (tokyo.json().get('data') or [])}
        bare_names = {e['name'] for e in (bare.json().get('data') or [])}
        self.assertNotIn('tokyo prior night', tokyo_names)
        # No city argument keeps the Pacific overnight floor.
        self.assertIn('tokyo prior night', bare_names)

    def test_tokyo_today_still_finds_pacific_midnight_row(self):
        tokyo_today = datetime(2026, 11, 18).date()
        Event.objects.create(
            name='tokyo tonight',
            artist='A',
            start_date=_pacific_midnight(tokyo_today),
            forLocation='Tokyo',
            is_duplicate=False,
            suppressed=False,
            is_event=True,
            venue=Venue.objects.create(address='somewhere'),
        )
        frozen = _freeze_utc(2026, 11, 18, 11, 0)
        with mock.patch('django.utils.timezone.now', return_value=frozen):
            res = self.client.get(
                '/v1/event/date/',
                {'date': tokyo_today.strftime('%Y-%m-%d'), 'city': 'Tokyo'},
            )
        self.assertEqual(res.status_code, 200)
        names = {e['name'] for e in (res.json().get('data') or [])}
        self.assertIn('tokyo tonight', names)

    def test_range_feed_honors_city_floor(self):
        yesterday = datetime(2026, 11, 17).date()
        today = datetime(2026, 11, 18).date()
        Event.objects.create(
            name='tokyo prior night range',
            artist='A',
            start_date=_pacific_midnight(yesterday),
            forLocation='Tokyo',
            is_duplicate=False,
            suppressed=False,
            is_event=True,
            venue=Venue.objects.create(address='somewhere'),
        )
        frozen = _freeze_utc(2026, 11, 18, 11, 0)
        with mock.patch('django.utils.timezone.now', return_value=frozen):
            res = self.client.get(
                '/v1/event/date/range/',
                {
                    'start': yesterday.strftime('%Y-%m-%d'),
                    'end': today.strftime('%Y-%m-%d'),
                    'city': 'Tokyo',
                },
            )
        self.assertEqual(res.status_code, 200)
        names = {e['name'] for e in (res.json().get('data') or [])}
        self.assertNotIn('tokyo prior night range', names)


class CityClockHideTests(TestCase):
    def test_berlin_clock_end_hides_on_berlin_time(self):
        day = datetime(2026, 11, 29).date()
        ev = Event.objects.create(
            name='berlin late set',
            artist='A',
            start_date=_pacific_midnight(day),
            end_date=_pacific_midnight(day),
            end_time='11:00 PM',
            forLocation='Berlin',
            is_duplicate=False,
            suppressed=False,
            is_event=True,
            venue=Venue.objects.create(address='somewhere'),
        )
        hide = event_clock_hide_after(ev)
        # 11:00 PM Berlin + 1 hour = midnight Berlin on Nov 30.
        expected = datetime(2026, 11, 30, 0, 0, tzinfo=ZoneInfo('Europe/Berlin'))
        self.assertEqual(hide, expected)

    def test_event_without_city_keeps_pacific_clock_hide(self):
        day = datetime(2026, 11, 29).date()
        ev = Event.objects.create(
            name='no city clock',
            artist='A',
            start_date=_pacific_midnight(day),
            end_date=_pacific_midnight(day),
            end_time='10:00 AM',
            is_duplicate=False,
            suppressed=False,
            is_event=True,
            venue=Venue.objects.create(address='somewhere'),
        )
        hide = event_clock_hide_after(ev)
        expected = timezone.make_aware(
            datetime.combine(day, time(11, 0))
        )
        self.assertEqual(hide, expected)
