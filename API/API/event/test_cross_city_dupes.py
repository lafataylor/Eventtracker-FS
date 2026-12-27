"""Cross-city duplicate pairs must never form (LAF-133).

Owner 2026-12-01: duplicates review was pairing events from different cities.
Matching / EventMatch may only form within the same metro (forLocation), with
unknown/blank city handled carefully so flyer-only glue cannot invent a
cross-city pair.
"""
from datetime import datetime, time, timedelta

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from c_admin.models import Account
from event.dedupe import (
    FUZZY_THRESHOLD,
    cities_compatible,
    event_signature,
    find_fuzzy_pairs,
    score_pair,
    wide_net_reason,
)
from event.fixture_dates import upcoming_local_day
from event.models import Event, EventMatch, Venue


class CrossCityDedupeTests(TestCase):
    def setUp(self):
        self.day = upcoming_local_day(5)
        self.la = Account.objects.create(user='la_acct', forLocation='Los Angeles')
        self.berlin = Account.objects.create(
            user='ber_acct', forLocation='Berlin')
        self.untagged = Account.objects.create(
            user='no_city_acct', forLocation=None)

    def _when(self, day=None, hour=21):
        return timezone.make_aware(
            datetime.combine(day or self.day, time(hour, 0)))

    def _ev(self, name, post, for_location=None, poster=None, venue='Room',
            address='Main 1', city='Somewhere', start_time='21:00',
            image_dhash=None, **kw):
        return Event.objects.create(
            name=name, shortcode=post, start_date=self._when(),
            start_time=start_time,
            orig_link='https://www.instagram.com/p/%s/' % post,
            forLocation=for_location,
            poster=poster, is_event=True, is_duplicate=False,
            suppressed=False, image_dhash=image_dhash,
            venue=Venue.objects.create(name=venue, address=address, city=city),
            **kw)

    def _sigs(self, a, b):
        a = Event.objects.select_related('venue', 'poster').get(id=a.id)
        b = Event.objects.select_related('venue', 'poster').get(id=b.id)
        return event_signature(a), event_signature(b)

    def test_different_known_cities_score_zero_despite_identical_titles(self):
        a = self._ev('Techno Marathon', 'POSTA', for_location='Berlin',
                     poster=self.berlin, venue='Berghain', address='Am Wriezener')
        b = self._ev('Techno Marathon', 'POSTB', for_location='Los Angeles',
                     poster=self.la, venue='Exchange LA', address='618 S Spring')
        sa, sb = self._sigs(a, b)
        self.assertFalse(cities_compatible(sa, sb))
        self.assertEqual(score_pair(sa, sb), 0.0)
        self.assertIsNone(wide_net_reason(sa, sb))
        self.assertEqual(list(find_fuzzy_pairs([sa, sb])), [])

    def test_la_alias_matches_los_angeles_canonical(self):
        a = self._ev('Hood Rave', 'POSTA', for_location='LA', poster=self.la,
                     venue='The Echo', address='1822 Sunset')
        b = self._ev('Hood Rave', 'POSTB', for_location='Los Angeles',
                     poster=self.la, venue='The Echo', address='1822 Sunset')
        sa, sb = self._sigs(a, b)
        self.assertTrue(cities_compatible(sa, sb))
        self.assertGreaterEqual(score_pair(sa, sb), FUZZY_THRESHOLD)

    def test_same_known_city_still_pairs(self):
        a = self._ev('Cumbia Night', 'POSTA', for_location='Mexico City',
                     venue='Zinco', address='Motolinía 20', city='CDMX')
        b = self._ev('Cumbia Night', 'POSTB', for_location='Mexico City',
                     venue='Zinco', address='Motolinía 20', city='CDMX')
        sa, sb = self._sigs(a, b)
        self.assertTrue(cities_compatible(sa, sb))
        pairs = list(find_fuzzy_pairs([sa, sb]))
        self.assertEqual(len(pairs), 1)

    def test_poster_forlocation_fallback_when_event_blank(self):
        a = self._ev('Same Show', 'POSTA', for_location=None, poster=self.berlin,
                     venue='Watergate', address='Falckenstein 49')
        b = self._ev('Same Show', 'POSTB', for_location=None, poster=self.la,
                     venue='Exchange LA', address='618 S Spring')
        sa, sb = self._sigs(a, b)
        self.assertEqual(sa.get('city_metros'), frozenset({'Berlin'}))
        self.assertEqual(sb.get('city_metros'), frozenset({'Los Angeles'}))
        self.assertFalse(cities_compatible(sa, sb))
        self.assertEqual(list(find_fuzzy_pairs([sa, sb])), [])

    def test_both_unknown_still_compatible_for_titled_dupes(self):
        # Existing fixtures often leave forLocation blank; blank×blank must
        # keep working so true same-city untagged dupes still queue.
        a = self._ev('Blank City Rave', 'POSTA', for_location=None,
                     poster=self.untagged)
        b = self._ev('Blank City Rave', 'POSTB', for_location=None,
                     poster=self.untagged)
        sa, sb = self._sigs(a, b)
        self.assertTrue(cities_compatible(sa, sb))
        self.assertGreaterEqual(score_pair(sa, sb), FUZZY_THRESHOLD)

    def test_known_vs_unknown_requires_same_place(self):
        # Careful: a Berlin-tagged card must not flyer-glue to an untagged
        # different room. Same room may still pair (likely a missing tag).
        shared_hash = 'aaaaaaaaaaaaaaaa'
        a = self._ev('Template Night', 'POSTA', for_location='Berlin',
                     poster=self.berlin, venue='Club A', address='One 1',
                     image_dhash=shared_hash)
        b = self._ev('Template Night', 'POSTB', for_location=None,
                     poster=self.untagged, venue='Club B', address='Two 2',
                     image_dhash=shared_hash)
        sa, sb = self._sigs(a, b)
        self.assertFalse(cities_compatible(sa, sb))
        self.assertEqual(list(find_fuzzy_pairs([sa, sb])), [])

        c = self._ev('Template Night', 'POSTC', for_location=None,
                     poster=self.untagged, venue='Club A', address='One 1',
                     image_dhash=shared_hash)
        sa2, sc = self._sigs(a, c)
        self.assertTrue(cities_compatible(sa2, sc))

    def test_detect_duplicates_does_not_queue_cross_city_pair(self):
        a = self._ev('City Split Show', 'POSTA', for_location='Bali',
                     venue='La Favela', address='Seminyak 1')
        b = self._ev('City Split Show', 'POSTB', for_location='Berlin',
                     venue='About Blank', address='Markgrafendamm 24')
        call_command('detect_duplicates', '--fuzzy',
                     '--auto-merge-threshold', '95')
        self.assertEqual(EventMatch.objects.count(), 0)
        a.refresh_from_db()
        b.refresh_from_db()
        self.assertFalse(a.suppressed or b.suppressed)

    def test_pending_cross_city_pair_is_rejected_on_rerun(self):
        a = self._ev('Stale Cross City', 'POSTA', for_location='Bali')
        b = self._ev('Stale Cross City', 'POSTB', for_location='Mexico City')
        lo, hi = sorted((a.id, b.id))
        EventMatch.objects.create(
            event_a_id=lo, event_b_id=hi, score=90.0,
            match_type='fuzzy', status='pending')
        call_command('detect_duplicates', '--fuzzy',
                     '--auto-merge-threshold', '95')
        m = EventMatch.objects.get(event_a_id=lo, event_b_id=hi)
        self.assertEqual(m.status, 'rejected')
        self.assertIsNotNone(m.reviewed_at)
