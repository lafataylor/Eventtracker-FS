"""Why a pending pair matched — atomic owner-facing chips (LAF-128).

EventMatch only stores match_type + score. pair_reason re-derives an
internal combo code; pair_reason_chips expands it to the 6 easy-to-tell-
apart chips the duplicates UI shows (owner 2026-12-01).
"""
from datetime import datetime, time, timedelta

from django.test import TestCase
from django.utils import timezone

from c_admin.models import Account
from event.dedupe import (
    ATOMIC_CHIPS,
    REASON_TO_CHIPS,
    event_signature,
    pair_reason,
    pair_reason_chips,
    pair_reason_payload,
    wide_net_reason,
)
from event.fixture_dates import upcoming_local_day
from event.models import Event, Venue


class PairReasonTests(TestCase):
    def setUp(self):
        self.day = upcoming_local_day(4)
        self.acct = Account.objects.create(user='reason_acct', forLocation='LA')

    def _ev(self, name, post, venue='Room', address='Main 1', city='LA',
            day=None, start_time=None, poster=None, image_dhash=None, **kw):
        when = timezone.make_aware(
            datetime.combine(day or self.day, time(21, 0)))
        return Event.objects.create(
            name=name, shortcode=post, start_date=when, start_time=start_time,
            orig_link='https://www.instagram.com/p/%s/' % post,
            poster=poster or self.acct, is_event=True, is_duplicate=False,
            suppressed=False, image_dhash=image_dhash,
            venue=Venue.objects.create(name=venue, address=address, city=city),
            **kw)

    def _sigs(self, a, b):
        a = Event.objects.select_related('venue').get(id=a.id)
        b = Event.objects.select_related('venue').get(id=b.id)
        return event_signature(a), event_signature(b)

    def test_six_atomic_chips_with_owner_colors(self):
        self.assertEqual(set(ATOMIC_CHIPS), {
            'title', 'place', 'time', 'flyer', 'instagram', 'poster',
        })
        self.assertEqual(ATOMIC_CHIPS['title']['color'], '#38BDF8')
        self.assertEqual(ATOMIC_CHIPS['place']['color'], '#F59E0B')
        self.assertEqual(ATOMIC_CHIPS['time']['color'], '#A78BFA')
        self.assertEqual(ATOMIC_CHIPS['flyer']['color'], '#FB7185')
        self.assertEqual(ATOMIC_CHIPS['instagram']['color'], '#34D399')
        self.assertEqual(ATOMIC_CHIPS['poster']['color'], '#94A3B8')
        self.assertEqual(ATOMIC_CHIPS['poster']['label'], 'Same account')

    def test_twelve_combo_codes_expand_to_atomics(self):
        # Live reasons + legacy weak-only codes kept for stale pending rows.
        live = {
            'same_title_same_place', 'same_title', 'same_artists_same_place',
            'same_place_near_title', 'same_place_similar_title',
            'same_flyer', 'similar_flyer', 'mixed_title_flyer_lineup',
            'partial_title_review',
            'exact_link', 'fused',
        }
        legacy = {
            'same_place_untitled', 'same_place_same_time', 'same_place_day',
            'venue_anchor',
        }
        self.assertTrue(live.issubset(REASON_TO_CHIPS))
        self.assertTrue(legacy.issubset(REASON_TO_CHIPS))
        # Combo example: title + place, not one mashed label.
        self.assertEqual(
            REASON_TO_CHIPS['same_title_same_place'], ('title', 'place'))
        self.assertEqual(
            REASON_TO_CHIPS['same_artists_same_place'], ('title', 'place'))
        self.assertEqual(
            REASON_TO_CHIPS['venue_anchor'], ('poster', 'place', 'time'))

    def test_exact_link_is_instagram_chip(self):
        a = self._ev('Same Show', 'POSTA', venue='Club')
        b = self._ev('Same Show', 'POSTB', venue='Club')
        sa, sb = self._sigs(a, b)
        self.assertEqual(pair_reason('exact_link', sa, sb), 'exact_link')
        payload = pair_reason_payload('exact_link', sa, sb)
        self.assertEqual(
            [c['id'] for c in payload['chips']], ['instagram'])
        self.assertEqual(payload['chips'][0]['label'], 'Instagram link')

    def test_same_title_different_rooms_is_title_only(self):
        a = self._ev('Happy Hour', 'POSTA', venue='Bar Uno', address='Tonalá 23')
        b = self._ev('Happy Hour', 'POSTB', venue='Cantina Dos', address='Juárez 70')
        sa, sb = self._sigs(a, b)
        self.assertEqual(wide_net_reason(sa, sb), 'same_title')
        _code, chips = pair_reason_chips('fuzzy', sa, sb)
        self.assertEqual([c['id'] for c in chips], ['title'])

    def test_matching_artists_at_one_place_show_title_and_place(self):
        # Lineup primary uses the Title chip (bill identity); place supports.
        a = self._ev(None, 'POSTA', venue='Bazaar', address='Tonala 308 Roma',
                     artist='Diplo, Four Tet')
        b = self._ev(None, 'POSTB', venue='Bazaar', address='Tonala 308 Roma Sur',
                     artist='Four Tet, Diplo')
        sa, sb = self._sigs(a, b)
        self.assertEqual(pair_reason('fuzzy', sa, sb), 'same_artists_same_place')
        _code, chips = pair_reason_chips('fuzzy', sa, sb)
        self.assertEqual([c['id'] for c in chips], ['title', 'place'])

    def test_bare_venue_anchor_without_primary_is_not_emitted(self):
        a = self._ev(None, 'POSTA', venue='Bazaar', address='Tonala 308 Roma')
        b = self._ev(None, 'POSTB', venue='Bazaar', address='Tonala 308 Roma Sur')
        sa, sb = self._sigs(a, b)
        self.assertIsNone(wide_net_reason(sa, sb))
        self.assertEqual(pair_reason('fuzzy', sa, sb), 'fuzzy')

    def test_same_flyer_is_flyer_chip(self):
        # MATCH-band same artwork, unrelated titles/rooms: Flyer alone is
        # the sole scoring basis — chips must not invent Title/Place.
        dhash = '0123456789abcdef'
        a = self._ev('Alpha Night', 'POSTA', venue='Room A', image_dhash=dhash)
        b = self._ev('Beta Party', 'POSTB', venue='Room B', address='Other 9',
                     image_dhash=dhash)
        sa, sb = self._sigs(a, b)
        _code, chips = pair_reason_chips('fuzzy', sa, sb)
        self.assertEqual([c['id'] for c in chips], ['flyer'])
        self.assertEqual(chips[0]['color'], '#FB7185')

    def test_similar_flyer_with_title_primary_shows_flyer_and_title(self):
        # Mid-band + matching lineup. Title-core sort that clears the
        # same_title bar is labeled same_title before similar_flyer in
        # wide_net_reason (2026-12-07 venue-suffix / subset gate); lineup
        # primary still reaches similar_flyer. Artist agreement maps to
        # the Title chip — owner 2026-12-02: do not hide it behind Flyer.
        base = '0123456789abcdef'
        flipped = format(int(base, 16) ^ 0x3FFF, '016x')  # 14 bits
        a = self._ev('Alpha Night', 'POSTA',
                     venue='Hall One', address='One 1',
                     artist='Phase One, Signals', image_dhash=base)
        b = self._ev('Beta Party', 'POSTB',
                     venue='Hall Two', address='Two 2',
                     artist='Signals, Phase One', image_dhash=flipped)
        sa, sb = self._sigs(a, b)
        code, chips = pair_reason_chips('fuzzy', sa, sb)
        self.assertEqual(code, 'similar_flyer')
        self.assertEqual([c['id'] for c in chips], ['flyer', 'title'])

    def test_fused_across_adjacent_days_shows_title_and_place(self):
        # Same room + title on adjacent days: fused path. Place also holds,
        # so chips must not hide it behind Title alone.
        a = self._ev('Sunset Rave', 'POSTA', venue='Foro', address='Main 1',
                     day=self.day)
        b = self._ev('Sunset Rave', 'POSTB', venue='Foro', address='Main 1',
                     day=self.day + timedelta(days=1))
        sa, sb = self._sigs(a, b)
        self.assertIsNone(wide_net_reason(sa, sb))
        self.assertEqual(pair_reason('fuzzy', sa, sb), 'fused')
        _code, chips = pair_reason_chips('fuzzy', sa, sb)
        self.assertEqual([c['id'] for c in chips], ['title', 'place'])
