"""Clock strings that differ only by a leading hour zero are one time.

Owner 2026-12-13. The Little Lions Elf pair (events 102273 / 104503)
stores 7:00 PM and 07:00 PM, the same flyer, and the same room. Matching
compared those clocks after normalize_text, which keeps the leading zero,
so the 98% flyer auto-merge stayed off and the pair sat on review at 85.

A real hour difference must stay unaligned. A blank time is not equal to
a clock in this change.
"""
from datetime import datetime, time, timedelta

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from c_admin.models import Account
from event.dedupe import (
    candidate_pair_score,
    event_signature,
    score_pair,
)
from event.fixture_dates import upcoming_local_day
from event.models import Event, EventMatch, Venue


ELF_HASH = '2b331f2b2565dc03'


class ClockLeadingZeroTests(TestCase):
    def setUp(self):
        self.day = upcoming_local_day(7)
        self.acct = Account.objects.create(
            user='littlelions_socialclub', forLocation='Los Angeles')
        self.room_a = Venue.objects.create(
            name='Little Lions Social Club',
            address='689 Imperial Street, Los Angeles, CA, US',
            city='Los Angeles')
        self.room_b = Venue.objects.create(
            name='Little Lions Social Club', address='', city='Los Angeles')

    def _ev(self, name, post, venue, start_time):
        when = timezone.make_aware(datetime.combine(self.day, time(19, 0)))
        end = timezone.make_aware(
            datetime.combine(self.day + timedelta(days=4), time(22, 0)))
        return Event.objects.create(
            name=name, shortcode=post, start_date=when, end_date=end,
            start_time=start_time, end_time='10:00 PM',
            image_dhash=ELF_HASH,
            orig_link='https://www.instagram.com/p/%s/' % post,
            poster=self.acct, is_event=True, is_duplicate=False,
            suppressed=False, forLocation='Los Angeles', venue=venue)

    def _elf_pair(self, time_a, time_b):
        a = self._ev(
            'Christmas Movie Night: Elf', 'Dgge18vmPMD', self.room_a, time_a)
        b = self._ev(
            'Movie Night - Elf', 'Dg3P7L9GB7r', self.room_b, time_b)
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

    def test_elf_pair_leading_zero_clock_auto_merges(self):
        # Identical flyer, same room, 7:00 PM vs 07:00 PM. Older title
        # rules leave this at the 85 review score while the clocks differ.
        a, b = self._elf_pair('7:00 PM', '07:00 PM')
        sa = event_signature(Event.objects.select_related('venue').get(id=a.id))
        sb = event_signature(Event.objects.select_related('venue').get(id=b.id))
        self.assertLess(score_pair(sa, sb), 95)
        self.assertIsNotNone(candidate_pair_score(sa, sb))
        self._run()
        self.assertEqual(len(self._visible(a, b)), 1)

    def test_seven_vs_eight_does_not_auto_merge_from_the_flyer_alone(self):
        # Same flyer and room, real hour difference. Flyer auto-merge
        # stays off; the pair may queue, but both cards stay up.
        a, b = self._elf_pair('7:00 PM', '8:00 PM')
        self._run()
        self.assertEqual(len(self._visible(a, b)), 2)
        self.assertTrue(EventMatch.objects.filter(
            event_a__in=[a, b], event_b__in=[a, b], status='pending').exists())
