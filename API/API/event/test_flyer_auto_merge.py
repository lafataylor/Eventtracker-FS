"""Auto-merge near-identical flyers (owner 2026-12-13).

Flyer similarity is the existing 64-bit dhash Hamming distance, read from
the stored image_dhash only. 98% or closer on that scale is at most 1
differing bit (0 bits = 100%, 1 bit = 98.4375%, 2 bits = 96.875%).

The Lodge Room pair (events 103378 / 104491) is the case: same room, same
night, same stored hash, titles and lineups that do not clear the older
auto-merge bars. A looser flyer must stay on review. Empty hashes stay
neutral and must not auto-merge.
"""
from datetime import datetime, time, timedelta

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from c_admin.models import Account
from event.dedupe import (
    DHASH_AUTO_MERGE_BITS,
    candidate_pair_score,
    event_signature,
    score_pair,
)
from event.imagehash import hamming
from event.fixture_dates import upcoming_local_day
from event.models import Event, EventMatch, Venue


LODGE_HASH = '7f77b4b4781a736a'


def _flip_bits(hex_hash, n):
    value = int(hex_hash, 16)
    for i in range(n):
        value ^= (1 << i)
    return f'{value:016x}'


class FlyerAutoMergeTests(TestCase):
    def setUp(self):
        self.day = upcoming_local_day(5)
        self.acct = Account.objects.create(
            user='lodgeroom', forLocation='Los Angeles')
        self.room = Venue.objects.create(
            name='Lodge Room', address='Highland Park', city='Los Angeles')

    def _ev(self, name, post, artist, image_dhash, start_time='7:00 PM',
            venue=None):
        when = timezone.make_aware(datetime.combine(self.day, time(19, 0)))
        return Event.objects.create(
            name=name, shortcode=post, start_date=when, start_time=start_time,
            artist=artist, image_dhash=image_dhash,
            orig_link='https://www.instagram.com/p/%s/' % post,
            poster=self.acct, is_event=True, is_duplicate=False,
            suppressed=False, forLocation='Los Angeles',
            venue=venue or self.room)

    def _lodge_pair(self, hash_a, hash_b):
        a = self._ev(
            'Allah-Las with PayCheque & Sepe', 'Dgqd72bEipJ',
            'Allah-Las, PayCheque, Sepe', hash_a)
        b = self._ev(
            'Allah-Las at Lodge Room', 'Dg3FN45Rsfz',
            'Allah-Las', hash_b)
        return a, b

    def _run(self):
        call_command(
            'detect_duplicates', '--fuzzy', '--auto-merge-threshold', '95')

    def _visible(self, a, b):
        alive = []
        for event in (a, b):
            event.refresh_from_db()
            if not event.suppressed:
                alive.append(event)
        return alive

    def test_98_percent_maps_onto_one_dhash_bit(self):
        # 64-bit dhash: agreeing bits / 64. 98% is not a second measure.
        self.assertEqual(DHASH_AUTO_MERGE_BITS, 1)
        self.assertEqual(hamming(LODGE_HASH, LODGE_HASH), 0)
        self.assertGreaterEqual((64 - 0) / 64 * 100, 98)
        self.assertGreaterEqual((64 - 1) / 64 * 100, 98)
        self.assertLess((64 - 2) / 64 * 100, 98)
        self.assertEqual(hamming(LODGE_HASH, _flip_bits(LODGE_HASH, 2)), 2)

    def test_lodge_room_near_identical_flyer_auto_merges(self):
        # Stored hashes match (Hamming 0). Older rules leave both cards up:
        # leftover titles and stored lineups miss the auto-merge bars.
        a, b = self._lodge_pair(LODGE_HASH, LODGE_HASH)
        sa = event_signature(Event.objects.select_related('venue').get(id=a.id))
        sb = event_signature(Event.objects.select_related('venue').get(id=b.id))
        self.assertLess(score_pair(sa, sb), 95)
        self.assertIsNotNone(candidate_pair_score(sa, sb))
        self._run()
        self.assertEqual(len(self._visible(a, b)), 1)

    def test_one_bit_flyer_still_auto_merges_the_lodge_room_pair(self):
        # 1 bit is 98.4375%, still inside the owner's 98% bar.
        a, b = self._lodge_pair(LODGE_HASH, _flip_bits(LODGE_HASH, 1))
        self._run()
        self.assertEqual(len(self._visible(a, b)), 1)

    def test_looser_flyer_does_not_auto_merge_from_the_flyer_alone(self):
        # 3 bits is 95.3%, inside the old same-flyer review band (<=6) and
        # under 98%. Use disagreeing lineups so the same-room artist path
        # cannot auto-merge once comma-joined bills compare correctly
        # (owner 2026-12-18); this test is about the flyer bar alone.
        a = self._ev(
            'Allah-Las with PayCheque & Sepe', 'Dgqd72bEipJ',
            'PayCheque, Sepe', _flip_bits(LODGE_HASH, 0))
        b = self._ev(
            'Allah-Las at Lodge Room', 'Dg3FN45Rsfz',
            'Local Support Act', _flip_bits(LODGE_HASH, 3))
        self._run()
        self.assertEqual(len(self._visible(a, b)), 2)
        self.assertTrue(EventMatch.objects.filter(
            event_a__in=[a, b], event_b__in=[a, b], status='pending').exists())

    def test_empty_hashes_do_not_auto_merge(self):
        # Disagreeing lineups: empty hashes must stay neutral and must not
        # fall through to same-room auto-merge on a shared headliner token.
        a = self._ev(
            'Allah-Las with PayCheque & Sepe', 'Dgqd72bEipJ',
            'PayCheque, Sepe', None)
        b = self._ev(
            'Allah-Las at Lodge Room', 'Dg3FN45Rsfz',
            'Local Support Act', None)
        self._run()
        self.assertEqual(len(self._visible(a, b)), 2)
        a.refresh_from_db()
        b.refresh_from_db()
        self.assertFalse(a.is_duplicate or b.is_duplicate)
