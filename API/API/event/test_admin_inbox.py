"""The admin events list is an inbox of what is coming up, not a dump.

Owner, 2026-09-18: "I'm seeing events from yesterday still showing in the
admin panel... events should automatically stop showing as soon as they
ended", "if something doesn't have a start or end date, it should not make it
through", and "the backend is slower and laggier than I've ever seen it".

Measured that day: the list served 3,235 rows in 8.5 s (3.8 MB) because it
filtered on `timestamp` (49 hours back, so every future row plus two past
days), hid nothing (521 rows already hidden as duplicates, 25 classified
not-an-event, 31 undated), listed every date of a recurring series as its own
row, and ran one query per venue and one per poster. These tests pin the
inbox definition: visible, classified, one card per series, and a bounded
number of queries.

2026-12-13 (LAF-266): "upcoming" now matches the public feed cutoff, so a
date-only yesterday stays listed until 5 AM Pacific and a parseable clock
end leaves one hour after that end. Midnight is no longer the admin floor.
"""
from datetime import datetime, time, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

import jwt
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from c_auth.models import User
from .models import Event, Venue

LA = ZoneInfo('America/Los_Angeles')


def _freeze_la(year, month, day, hour, minute=0):
    """UTC-aware instant for ``timezone.now`` at a Pacific wall clock."""
    local = datetime(year, month, day, hour, minute, tzinfo=LA)
    return local.astimezone(timezone.timezone.utc)


class AdminInboxTests(TestCase):
    def setUp(self):
        u = User.objects.create(email='inbox@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')
        self.today = timezone.localdate()

    def _local(self, day, hour):
        return timezone.make_aware(datetime.combine(day, time(hour, 0)))

    def _ev(self, name, days, **kw):
        day = self.today + timedelta(days=days)
        base = dict(name=name, start_date=self._local(day, 21), start_time='09:00 PM',
                    is_event=True, is_duplicate=False, suppressed=False,
                    timestamp=timezone.now(),
                    shortcode='P%s' % name.replace(' ', ''), 
                    orig_link='https://www.instagram.com/p/P%s/' % name.replace(' ', ''),
                    venue=Venue.objects.create(address='somewhere'))
        base.update(kw)
        if 'start_date' in kw and kw['start_date'] is None:
            base['start_date'] = None
        return Event.objects.create(**base)

    def _list(self):
        res = self.client.get('/v1/admin/event/', HTTP_AUTHORIZATION='Token ' + self.tok)
        self.assertEqual(res.status_code, 200)
        return res.json()['data']

    def _names(self):
        return {r['name'] for r in self._list()}

    def test_yesterdays_event_is_gone_and_todays_is_listed(self):
        # After 5 AM Pacific the public feed has moved the calendar floor to
        # today, so yesterday must leave admin the same way (LAF-266).
        self._ev('yesterday', -1)
        self._ev('today', 0)
        self._ev('next week', 7)
        frozen = _freeze_la(self.today.year, self.today.month, self.today.day, 6)
        with mock.patch('django.utils.timezone.now', return_value=frozen):
            self.assertEqual(self._names(), {'today', 'next week'})

    def test_an_event_earlier_today_still_counts_as_today(self):
        # Day granularity: the owner's "as soon as they ended" is met at
        # midnight, not mid-evening, so a 9 PM party is still listed at 11 PM.
        self._ev('this morning', 0, start_date=self._local(self.today, 9))
        self.assertEqual(self._names(), {'this morning'})

    def test_hidden_duplicates_and_non_events_are_not_listed(self):
        self._ev('shown', 1)
        self._ev('hidden by the old flag', 1, is_duplicate=True)
        self._ev('hidden by the dedupe', 1, suppressed=True)
        self._ev('a menu photo', 1, is_event=False)
        self.assertEqual(self._names(), {'shown'})

    def test_an_unclassified_row_is_listed(self):
        # is_event NULL means never classified, not "not an event".
        self._ev('unclassified', 1, is_event=None)
        self.assertEqual(self._names(), {'unclassified'})

    def test_undated_rows_are_not_listed(self):
        self._ev('no date', 0, start_date=None)
        self._ev('dated', 1)
        self.assertEqual(self._names(), {'dated'})

    def test_a_festival_that_started_two_days_ago_and_ends_tomorrow_is_listed(self):
        self._ev('festival', -2, end_date=self._local(self.today + timedelta(days=1), 23))
        self.assertEqual(self._names(), {'festival'})

    def test_a_month_long_span_that_started_weeks_ago_is_not_listed(self):
        # Extraction mistake, not a festival: "Lightning in a Bottle" stored
        # as Aug 21 to Sep 18 sat in the list for a month.
        self._ev('four week span', -28, end_date=self._local(self.today, 23))
        self.assertEqual(self._names(), set())

    def test_a_recurring_series_is_one_row_with_every_date(self):
        first = self._ev('weekly', 1, shortcode='W', orig_link='https://www.instagram.com/p/W/')
        second = self._ev('weekly', 8, shortcode='W', orig_link='https://www.instagram.com/p/W/')
        rows = self._list()
        self.assertEqual([r['id'] for r in rows], [first.id])
        self.assertEqual(rows[0]['series_ids'], [first.id, second.id])

    def test_the_list_does_not_run_a_query_per_event(self):
        for i in range(30):
            self._ev('event %d' % i, 1 + i % 5)
        with CaptureQueriesContext(connection) as ctx:
            rows = self._list()
        self.assertEqual(len(rows), 30)
        # 2026-12-31: one extra query loads served-city timezones so the
        # inbox floor can follow each city's 5 AM. Still not per event.
        self.assertLessEqual(len(ctx), 7, 'venue and poster must be joined, not fetched per row')


class AdminOvernightCutoffTests(TestCase):
    """Admin list and search keep whatever the public feed still shows.

    Owner, 2026-12 (LAF-266): an event should stay findable in admin for as
    long as the public site still shows it. Public feeds keep yesterday until
    5 AM Pacific, then today; parseable clock ends leave one hour after that
    end; Late and date-only rows keep the calendar floor. The old admin
    inbox dropped yesterday at midnight, so a date-only night that the city
    page still listed (share 103434, 2026-12-12, no end time) was already
    gone from admin before dawn.
    """

    TODAY = datetime(2026, 12, 13).date()
    YESTERDAY = TODAY - timedelta(days=1)

    def setUp(self):
        u = User.objects.create(email='overnight@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')

    def _local(self, day, hour=0, minute=0):
        return timezone.make_aware(datetime.combine(day, time(hour, minute)))

    def _ev(self, name, day, **kw):
        base = dict(
            name=name,
            start_date=self._local(day, 0),
            is_event=True,
            is_duplicate=False,
            suppressed=False,
            timestamp=timezone.now(),
            shortcode='N%s' % name.replace(' ', ''),
            orig_link='https://www.instagram.com/p/N%s/' % name.replace(' ', ''),
            venue=Venue.objects.create(address='somewhere'),
        )
        base.update(kw)
        return Event.objects.create(**base)

    def _auth(self):
        return {'HTTP_AUTHORIZATION': 'Token ' + self.tok}

    def _frozen(self, hour, minute=0):
        return _freeze_la(self.TODAY.year, self.TODAY.month, self.TODAY.day,
                          hour, minute)

    def _list_names(self, frozen):
        with mock.patch('django.utils.timezone.now', return_value=frozen):
            res = self.client.get('/v1/admin/event/', **self._auth())
        self.assertEqual(res.status_code, 200)
        return {r['name'] for r in res.json()['data']}

    def _search_names(self, frozen, query):
        with mock.patch('django.utils.timezone.now', return_value=frozen):
            res = self.client.get(
                '/v1/admin/event/',
                {'city': 'all', 'limit': 25, 'offset': 0, 'q': query},
                **self._auth(),
            )
        self.assertEqual(res.status_code, 200)
        return {r['name'] for r in res.json()['data']['events']}

    def test_before_5am_date_only_yesterday_stays_on_the_list(self):
        # Share 103434: dated 2026-12-12, no end time. Before 5 AM PT on
        # 2026-12-13 the public feed still shows it, so admin must too.
        self._ev('share 103434', self.YESTERDAY)
        self._ev('today morning', self.TODAY, start_date=self._local(self.TODAY, 10))
        names = self._list_names(self._frozen(3))
        self.assertIn('share 103434', names)
        self.assertIn('today morning', names)

    def test_before_5am_date_only_yesterday_is_findable_in_search(self):
        self._ev('share 103434', self.YESTERDAY)
        names = self._search_names(self._frozen(3), 'share 103434')
        self.assertIn('share 103434', names)

    def test_at_5am_date_only_yesterday_leaves_list_and_search(self):
        self._ev('share 103434', self.YESTERDAY)
        self._ev('today morning', self.TODAY, start_date=self._local(self.TODAY, 10))
        frozen = self._frozen(5)
        self.assertNotIn('share 103434', self._list_names(frozen))
        self.assertIn('today morning', self._list_names(frozen))
        self.assertNotIn('share 103434', self._search_names(frozen, 'share 103434'))

    def test_two_days_ago_stays_gone_even_before_5am(self):
        older = self.YESTERDAY - timedelta(days=1)
        self._ev('stale night', older)
        names = self._list_names(self._frozen(3))
        self.assertNotIn('stale night', names)

    def test_late_yesterday_stays_until_the_calendar_floor(self):
        self._ev('after hours', self.YESTERDAY, end_time='Late', late=True)
        self.assertIn('after hours', self._list_names(self._frozen(3)))
        self.assertNotIn('after hours', self._list_names(self._frozen(5)))

    def test_clock_end_leaves_one_hour_after_even_inside_the_floor(self):
        # Yesterday 10 AM with a parseable end already left the public feed
        # at 11 AM yesterday. Overnight calendar floor must not bring it back.
        self._ev(
            'morning coffee',
            self.YESTERDAY,
            start_date=self._local(self.YESTERDAY, 10),
            end_date=self._local(self.YESTERDAY, 0),
            end_time='10:00 AM',
        )
        self.assertNotIn('morning coffee', self._list_names(self._frozen(3)))

    def test_today_clock_end_hides_one_hour_after(self):
        self._ev(
            'cars coffee',
            self.TODAY,
            start_date=self._local(self.TODAY, 8),
            end_date=self._local(self.TODAY, 0),
            end_time='10:00 AM',
        )
        self.assertIn('cars coffee', self._list_names(self._frozen(10, 30)))
        self.assertNotIn('cars coffee', self._list_names(self._frozen(11)))
        self.assertNotIn('cars coffee', self._search_names(self._frozen(11), 'cars coffee'))

    def test_overnight_clock_end_stays_until_end_plus_one_hour(self):
        self._ev(
            'late room',
            self.YESTERDAY,
            start_date=self._local(self.YESTERDAY, 22),
            end_date=self._local(self.TODAY, 0),
            end_time='2:00 AM',
        )
        self.assertIn('late room', self._list_names(self._frozen(2, 30)))
        self.assertNotIn('late room', self._list_names(self._frozen(3)))
