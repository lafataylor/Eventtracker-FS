"""Owner feedback 2026-09-02 on the duplicates page:

  "events on the duplicate page should be in chronological order"
  "events that have already happened should not be included on the duplicate
   page nor should they be in the system at all"
  "events that aren't events at all should obviously not be making it through"

Measured on production the same day: 1,532 of 1,676 pending pairs (91%) were
pairs where BOTH events had already happened, and 11 rows with is_event=False
were servable by the date feed, including "Remodeling Closure" and three
"9.12 event placeholder" rows.
"""
from datetime import datetime, time, timedelta

import jwt
from django.test import TestCase
from django.utils import timezone

from event.fixture_dates import upcoming_local_day
from event.models import Event, EventMatch, Venue
from c_auth.models import User


class DuplicateQueueTests(TestCase):
    def setUp(self):
        u = User.objects.create(email='q@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')
        # LOCAL time: the view's __date lookups cast to America/Los_Angeles,
        # so anchoring these fixtures on UTC would reproduce the view's own
        # bug and pass regardless of it.
        self.now = timezone.localtime(timezone.now())

    def _ev(self, name, days):
        return Event.objects.create(
            name=name, start_date=self.now + timedelta(days=days),
            is_event=True, is_duplicate=False, suppressed=False)

    def _pair(self, a, b):
        lo, hi = sorted((a, b), key=lambda e: e.id)
        return EventMatch.objects.create(event_a=lo, event_b=hi, score=90.0,
                                         match_type='fuzzy', status='pending')

    def _get(self):
        r = self.client.get('/v1/event/matches/?status=pending&limit=50',
                            HTTP_AUTHORIZATION='Token ' + self.tok)
        return r.json()

    def test_pairs_whose_events_both_passed_are_not_listed(self):
        self._pair(self._ev('Old A', -10), self._ev('Old B', -10))
        keep = self._pair(self._ev('Upcoming A', 5), self._ev('Upcoming B', 5))
        body = self._get()
        ids = [m['match_id'] for m in body['matches']]
        self.assertEqual(ids, [keep.id])
        self.assertEqual(body['pending_total'], 1,
                         'the header count must match the list under it')

    def test_a_pair_with_one_upcoming_side_is_kept(self):
        # only one side needs to still matter
        m = self._pair(self._ev('Old', -10), self._ev('Soon', 3))
        self.assertIn(m.id, [x['match_id'] for x in self._get()['matches']])

    def test_undated_pairs_are_kept(self):
        # undated rows never "pass"; they are exactly what needs reviewing
        a = Event.objects.create(name='Undated A', is_event=True,
                                 is_duplicate=False, suppressed=False)
        b = Event.objects.create(name='Undated B', is_event=True,
                                 is_duplicate=False, suppressed=False)
        m = self._pair(a, b)
        self.assertIn(m.id, [x['match_id'] for x in self._get()['matches']])

    def test_undated_pairs_sort_after_dated_ones(self):
        # Least() over two nullable dates returns NULL when both are NULL, and
        # NULLs sort FIRST by default - which would put the least informative
        # pairs at the top of the owner's queue.
        undated_a = Event.objects.create(name='U1', is_event=True,
                                         is_duplicate=False, suppressed=False)
        undated_b = Event.objects.create(name='U2', is_event=True,
                                         is_duplicate=False, suppressed=False)
        undated = self._pair(undated_a, undated_b)
        dated = self._pair(self._ev('Dated A', 9), self._ev('Dated B', 9))
        ids = [m['match_id'] for m in self._get()['matches']]
        self.assertEqual(ids, [dated.id, undated.id])

    def test_half_dated_pair_sorts_by_the_date_it_has(self):
        far = self._pair(self._ev('Far A', 20), self._ev('Far B', 20))
        half_a = self._ev('Half A', 2)
        half_b = Event.objects.create(name='Half B', is_event=True,
                                      is_duplicate=False, suppressed=False)
        half = self._pair(half_a, half_b)
        ids = [m['match_id'] for m in self._get()['matches']]
        self.assertEqual(ids, [half.id, far.id])

    def test_pairs_are_listed_in_chronological_order(self):
        far = self._pair(self._ev('Far A', 30), self._ev('Far B', 30))
        soon = self._pair(self._ev('Soon A', 2), self._ev('Soon B', 2))
        mid = self._pair(self._ev('Mid A', 10), self._ev('Mid B', 10))
        ids = [m['match_id'] for m in self._get()['matches']]
        self.assertEqual(ids, [soon.id, mid.id, far.id])

    def test_an_event_later_tonight_still_counts_as_upcoming(self):
        # Regression: `today` was computed in UTC while the SQL cast the
        # column to LA time, so from ~5pm LA onward a pair whose only live
        # side was TONIGHT dropped out of the queue - exactly when the owner
        # would be clearing duplicates before that night's shows.
        #
        # The clock is FROZEN at 18:30 LA: UTC-today only disagrees with
        # LA-today during those evening hours, so an unfrozen version of this
        # test passed WITH the bug present whenever the suite ran before 5pm
        # LA - a regression pin that only worked 7 hours a day.
        import zoneinfo
        from unittest import mock
        la = zoneinfo.ZoneInfo('America/Los_Angeles')
        local_evening = timezone.datetime(2026, 9, 10, 18, 30, tzinfo=la)
        # timezone.now() returns a UTC-aware datetime in real life, and the
        # bug lives in the difference between now().date() (UTC calendar day)
        # and localdate() (LA calendar day). Freezing to an LA-aware value
        # would make now().date() the LA date too and mask the very bug this
        # test exists to catch - which is exactly what the first version of
        # this test did, caught by mutation-testing it.
        frozen = local_evening.astimezone(timezone.timezone.utc)
        tonight = local_evening.replace(hour=23, minute=30)
        a = Event.objects.create(name='Tonight A', start_date=tonight,
                                 is_event=True, is_duplicate=False,
                                 suppressed=False)
        b = Event.objects.create(name='Tonight B', start_date=tonight,
                                 is_event=True, is_duplicate=False,
                                 suppressed=False)
        m = self._pair(a, b)
        # localdate() calls timezone.now() internally, so one patch covers
        # both the fixture's frame of reference and the view's.
        with mock.patch('django.utils.timezone.now', return_value=frozen):
            listed = [x['match_id'] for x in self._get()['matches']]
        self.assertIn(m.id, listed, "tonight's pair vanished from the queue")

    def test_pair_alive_only_through_an_undated_side_sorts_as_undated(self):
        # Decided behaviour, pinned on review advice: a pair kept in the
        # queue ONLY because one side is undated (the other has passed) has
        # nothing upcoming to rank on - ranking it on the dead date is the
        # exact bug that put January at the top of a chronological list, so
        # it sorts with the undated tail instead.
        undated = Event.objects.create(name='Undated side', is_event=True,
                                       is_duplicate=False, suppressed=False)
        mixed = self._pair(self._ev('Past side', -30), undated)
        dated = self._pair(self._ev('Dated A', 6), self._ev('Dated B', 6))
        ids = [m['match_id'] for m in self._get()['matches']]
        self.assertEqual(ids, [dated.id, mixed.id])

    def test_ordering_ignores_a_side_that_has_already_passed(self):
        # A pair survives because ONE side is upcoming, but it used to sort by
        # the earlier of the two - so a pair whose other side was months ago
        # led the list and "chronological" opened on last January.
        stale = self._pair(self._ev('Long Past', -240), self._ev('Next Week', 7))
        soon = self._pair(self._ev('Soon A', 2), self._ev('Soon B', 2))
        ids = [m['match_id'] for m in self._get()['matches']]
        self.assertEqual(ids, [soon.id, stale.id],
                         'a pair kept alive by a future side must rank on '
                         'that future date, not on its dead one')

class FeedExcludesNonEventsTests(TestCase):
    """The city pages call event/date/ and event/date/range/. Both filtered
    is_duplicate only, so rows the extractor had already classified as
    not-an-event were served to the public."""

    def setUp(self):
        # __date filters convert to the project timezone (America/Los_Angeles),
        # so the date string has to be derived in LOCAL time or the lookup
        # lands a day off. Midday local avoids the boundary entirely.
        local_day = upcoming_local_day(3)
        self.day = timezone.make_aware(
            datetime.combine(local_day, time(12, 0)))
        self.date_str = self.day.strftime('%Y-%m-%d')

    def _ev(self, name, **kw):
        base = dict(name=name, start_date=self.day, is_duplicate=False,
                    suppressed=False, is_event=True,
                    venue=Venue.objects.create(address='somewhere'))
        base.update(kw)
        return Event.objects.create(**base)

    def _names(self, data):
        return {e['name'] for e in (data.get('data') or [])}

    def test_date_feed_hides_known_non_events(self):
        self._ev('Real Party')
        self._ev('9.12 event placeholder', is_event=False)
        body = self.client.get(f'/v1/event/date/?date={self.date_str}').json()
        self.assertIn('Real Party', self._names(body))
        self.assertNotIn('9.12 event placeholder', self._names(body))

    def test_date_feed_keeps_unclassified_rows(self):
        # is_event NULL means never classified, not "not an event" - the same
        # rule search_events uses, so these stay findable
        self._ev('Unclassified', is_event=None)
        body = self.client.get(f'/v1/event/date/?date={self.date_str}').json()
        self.assertIn('Unclassified', self._names(body))

    def test_date_feed_hides_suppressed_duplicates(self):
        keeper = self._ev('Kept')
        self._ev('Hidden Copy', suppressed=True, canonical=keeper)
        body = self.client.get(f'/v1/event/date/?date={self.date_str}').json()
        self.assertNotIn('Hidden Copy', self._names(body))

    def test_range_feed_applies_the_same_rules(self):
        self._ev('Real In Range')
        self._ev('Placeholder In Range', is_event=False)
        start = (self.day - timedelta(days=1)).strftime('%Y-%m-%d')
        end = (self.day + timedelta(days=1)).strftime('%Y-%m-%d')
        body = self.client.get(
            f'/v1/event/date/range/?start={start}&end={end}').json()
        self.assertIn('Real In Range', self._names(body))
        self.assertNotIn('Placeholder In Range', self._names(body))


class HiddenSidePairsTests(TestCase):
    """A pair is only worth a decision while both sides are still listings.
    The page already drops suppressed sides; it did not drop a side hidden
    the older way (is_duplicate) or one classified not-an-event, so the owner
    was asked to compare an event with a card no visitor can see (12 of the
    218 pairs shown on 2026-09-14)."""

    def setUp(self):
        u = User.objects.create(email='h@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')
        self.now = timezone.localtime(timezone.now())

    def _ev(self, name, **kw):
        base = dict(name=name, start_date=self.now + timedelta(days=5),
                    is_event=True, is_duplicate=False, suppressed=False)
        base.update(kw)
        return Event.objects.create(**base)

    def _pair(self, a, b):
        lo, hi = sorted((a, b), key=lambda e: e.id)
        return EventMatch.objects.create(event_a=lo, event_b=hi, score=90.0,
                                         match_type='fuzzy', status='pending')

    def _ids(self):
        r = self.client.get('/v1/event/matches/?status=pending&limit=50',
                            HTTP_AUTHORIZATION='Token ' + self.tok)
        body = r.json()
        return [m['match_id'] for m in body['matches']], body['pending_total']

    def test_a_side_already_hidden_as_duplicate_drops_the_pair(self):
        self._pair(self._ev('Shown'), self._ev('Hidden', is_duplicate=True))
        keep = self._pair(self._ev('A'), self._ev('B'))
        ids, total = self._ids()
        self.assertEqual(ids, [keep.id])
        self.assertEqual(total, 1)

    def test_a_known_non_event_side_drops_the_pair(self):
        self._pair(self._ev('Shown'), self._ev('Menu photo', is_event=False))
        keep = self._pair(self._ev('A'), self._ev('B'))
        ids, total = self._ids()
        self.assertEqual(ids, [keep.id])
        self.assertEqual(total, 1)

    def test_an_unclassified_side_keeps_the_pair(self):
        # is_event NULL means never classified, not "not an event".
        m = self._pair(self._ev('Shown'), self._ev('Unclassified', is_event=None))
        self.assertIn(m.id, self._ids()[0])
