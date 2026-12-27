"""One-shot refresh_pending_duplicates (LAF-135).

After #119 (same-city gate), #115 (cluster collapse), and #114 (atomic chips),
pending EventMatch rows queued under older rules need a no-spend cleanup:
reject cross-city / stale pairs, re-score what remains. Grouping and chips
are read-time; this command only fixes the pending rows themselves.
"""
from datetime import datetime, time, timedelta
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from c_admin.models import Account
from event.dedupe import FUZZY_THRESHOLD, candidate_pair_score, event_signature
from event.fixture_dates import upcoming_local_day
from event.models import Event, EventMatch, Venue


class RefreshPendingDuplicatesTests(TestCase):
    def setUp(self):
        self.day = upcoming_local_day(5)
        self.la = Account.objects.create(user='la_rpd', forLocation='Los Angeles')
        self.berlin = Account.objects.create(
            user='ber_rpd', forLocation='Berlin')

    def _when(self, hour=21):
        return timezone.make_aware(
            datetime.combine(self.day, time(hour, 0)))

    def _ev(self, name, post, for_location=None, poster=None, venue='Room',
            address='Main 1', city='Somewhere', start_time='21:00', **kw):
        return Event.objects.create(
            name=name, shortcode=post, start_date=self._when(),
            start_time=start_time,
            orig_link='https://www.instagram.com/p/%s/' % post,
            forLocation=for_location,
            poster=poster, is_event=True, is_duplicate=False,
            suppressed=False,
            venue=Venue.objects.create(name=venue, address=address, city=city),
            **kw)

    def _pair(self, a, b, score=90.0, match_type='fuzzy', status='pending'):
        lo, hi = sorted((a, b), key=lambda e: e.id)
        return EventMatch.objects.create(
            event_a=lo, event_b=hi, score=score,
            match_type=match_type, status=status)

    def test_dry_run_rejects_nothing(self):
        a = self._ev('Cross Show', 'POSTA', for_location='Berlin',
                     poster=self.berlin)
        b = self._ev('Cross Show', 'POSTB', for_location='Los Angeles',
                     poster=self.la)
        m = self._pair(a, b)
        out = StringIO()
        call_command('refresh_pending_duplicates', stdout=out)
        m.refresh_from_db()
        self.assertEqual(m.status, 'pending')
        self.assertIn('DRY RUN', out.getvalue())
        self.assertIn('cross-city', out.getvalue())

    def test_apply_rejects_cross_city_pending(self):
        a = self._ev('Stale Cross', 'POSTA', for_location='Bali')
        b = self._ev('Stale Cross', 'POSTB', for_location='Berlin',
                     poster=self.berlin)
        m = self._pair(a, b, score=92.0)
        call_command('refresh_pending_duplicates', '--apply')
        m.refresh_from_db()
        self.assertEqual(m.status, 'rejected')
        self.assertIsNotNone(m.reviewed_at)

    def test_apply_does_not_touch_confirmed_or_rejected(self):
        a = self._ev('Keep Verdict A', 'POSTA', for_location='Berlin',
                     poster=self.berlin)
        b = self._ev('Keep Verdict B', 'POSTB', for_location='Los Angeles',
                     poster=self.la)
        c = self._ev('Keep Verdict C', 'POSTC', for_location='Bali')
        confirmed = self._pair(a, b, status='confirmed')
        rejected = self._pair(a, c, status='rejected')
        call_command('refresh_pending_duplicates', '--apply')
        confirmed.refresh_from_db()
        rejected.refresh_from_db()
        self.assertEqual(confirmed.status, 'confirmed')
        self.assertEqual(rejected.status, 'rejected')

    def test_apply_rejects_suppressed_side(self):
        a = self._ev('Alive', 'POSTA', for_location='Los Angeles',
                     poster=self.la)
        b = self._ev('Hidden', 'POSTB', for_location='Los Angeles',
                     poster=self.la)
        b.suppressed = True
        b.save(update_fields=['suppressed'])
        m = self._pair(a, b)
        call_command('refresh_pending_duplicates', '--apply')
        m.refresh_from_db()
        self.assertEqual(m.status, 'rejected')

    def test_apply_rejects_non_event_side_and_clears_queue(self):
        # Owner 2026-12-01: non-events in Manage Events / dupe queue —
        # reject (or same-post collapse via --exact) drops status=pending so
        # reviewable_matches no longer lists the pair.
        from event.visibility import reviewable_matches

        a = self._ev('Real Show', 'POSTA', for_location='Los Angeles',
                     poster=self.la)
        b = self._ev('Not An Event', 'POSTB', for_location='Los Angeles',
                     poster=self.la)
        b.is_event = False
        b.save(update_fields=['is_event'])
        fuzzy = self._pair(a, b, match_type='fuzzy')

        # Cross-post exact_link is unusual but must still leave the queue when
        # one side is a non-event (same-post cases are collapsed by --exact).
        c = self._ev('Keep Me', 'POSTC', for_location='Berlin',
                     poster=self.berlin)
        d = self._ev('Junk Slide', 'POSTD', for_location='Berlin',
                     poster=self.berlin)
        d.is_event = False
        d.save(update_fields=['is_event'])
        exact = self._pair(c, d, score=0.0, match_type='exact_link')

        out = StringIO()
        call_command('refresh_pending_duplicates', '--apply', stdout=out)
        fuzzy.refresh_from_db()
        exact.refresh_from_db()
        self.assertEqual(fuzzy.status, 'rejected')
        self.assertEqual(exact.status, 'rejected')
        self.assertIn('non-event-side', out.getvalue())
        today = timezone.localdate()
        pending_ids = set(
            reviewable_matches(today).filter(status='pending')
            .values_list('id', flat=True))
        self.assertNotIn(fuzzy.id, pending_ids)
        self.assertNotIn(exact.id, pending_ids)

    def test_apply_rejects_pair_that_no_longer_scores(self):
        # Same city but unrelated titles / rooms / times: old pending junk.
        a = self._ev('Totally Different One', 'POSTA',
                     for_location='Los Angeles', poster=self.la,
                     venue='Echo', address='1822 Sunset', start_time='18:00')
        b = self._ev('Completely Other Thing', 'POSTB',
                     for_location='Los Angeles', poster=self.la,
                     venue='Exchange', address='618 S Spring',
                     start_time='23:00')
        sa = event_signature(
            Event.objects.select_related('venue', 'poster').get(id=a.id))
        sb = event_signature(
            Event.objects.select_related('venue', 'poster').get(id=b.id))
        self.assertIsNone(candidate_pair_score(sa, sb))
        m = self._pair(a, b, score=85.0)
        call_command('refresh_pending_duplicates', '--apply')
        m.refresh_from_db()
        self.assertEqual(m.status, 'rejected')

    def test_apply_rescores_valid_same_city_pending(self):
        a = self._ev('Hood Rave', 'POSTA', for_location='Los Angeles',
                     poster=self.la, venue='The Echo', address='1822 Sunset')
        b = self._ev('Hood Rave', 'POSTB', for_location='Los Angeles',
                     poster=self.la, venue='The Echo', address='1822 Sunset')
        sa = event_signature(
            Event.objects.select_related('venue', 'poster').get(id=a.id))
        sb = event_signature(
            Event.objects.select_related('venue', 'poster').get(id=b.id))
        expected = candidate_pair_score(sa, sb)
        self.assertIsNotNone(expected)
        self.assertGreaterEqual(expected, FUZZY_THRESHOLD)
        m = self._pair(a, b, score=50.0)  # stale low score from an old rule
        call_command('refresh_pending_duplicates', '--apply')
        m.refresh_from_db()
        self.assertEqual(m.status, 'pending')
        self.assertEqual(m.score, expected)

    def test_exact_link_pending_left_to_exact_pass(self):
        # Two same-post distinct titled events: --exact should close the
        # pending exact_link pair as rejected (across clusters).
        a = self._ev('Friday Concert', 'SAMEPOST', for_location='Berlin',
                     poster=self.berlin, venue='Club A', address='One 1')
        b = self._ev('Saturday Market', 'SAMEPOST', for_location='Berlin',
                     poster=self.berlin, venue='Club B', address='Two 2',
                     start_time='14:00')
        # Force a different local day so same_post_is_redundant treats them
        # as distinct (name + date evidence).
        b.start_date = self._when() + timedelta(days=1)
        b.save(update_fields=['start_date'])
        m = self._pair(a, b, score=0.0, match_type='exact_link')
        call_command('refresh_pending_duplicates', '--apply')
        m.refresh_from_db()
        self.assertEqual(m.status, 'rejected')
