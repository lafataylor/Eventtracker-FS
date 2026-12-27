"""A wider net for the review page: similar title, or same place, same day.

Owner, 2026-09-18: "I'm also seeing a bunch of duplicates on the front end
that I feel like should be being caught. Can we set it up so it flags
anything with a similar image, similar title or similar location and date?"

Measured on production that evening (rows the nightly pass had already seen):
43 same-day pairs with near-identical titles were unflagged, ALL from one
account posting the same event twice; when the extractor writes the venue
differently on the two posts, the venue mismatch drags the fused score to
about 78, under the 82 bar. Another 178 shared a place and a day with a
missing title, the same start time, or a loosely similar title. Together
they touched 355 of 2,427 visible upcoming events. 201 more pairs shared a
place and a day but had different titles AND different times: those are
mostly different shows at one venue, and are deliberately NOT flagged.

A generic title ("Happy Hour") at two venues on one night still only
FLAGS: it must reach a human, not vanish. Same place plus the same
start time, or a near-title OCR typo at one room, is now strong enough
to auto-merge — those were the owner's 2026-09-22 screenshots.
"""
from datetime import datetime, time, timedelta

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from c_admin.models import Account
from .fixture_dates import upcoming_local_day
from .models import Event, EventMatch, Venue


class WideNetTests(TestCase):
    def setUp(self):
        self.day = upcoming_local_day(6)
        self.acct = Account.objects.create(user='one_account', forLocation='Berlin')

    def _ev(self, name, post, venue=None, address=None, city=None, day=None, hour=21,
            start_time=None, **kw):
        when = timezone.make_aware(datetime.combine(day or self.day, time(hour, 0)))
        base = dict(name=name, shortcode=post, start_date=when, start_time=start_time,
                    orig_link='https://www.instagram.com/p/%s/' % post, poster=self.acct,
                    is_event=True, is_duplicate=False, suppressed=False,
                    venue=Venue.objects.create(name=venue, address=address, city=city))
        base.update(kw)
        return Event.objects.create(**base)

    def _assert_the_old_rule_misses(self, a, b):
        # Guard: the fixture must reproduce the production miss, or the test
        # proves nothing about the wide net.
        from event.dedupe import FUZZY_THRESHOLD, event_signature, score_pair
        a = Event.objects.select_related('venue').get(id=a.id)
        b = Event.objects.select_related('venue').get(id=b.id)
        s = score_pair(event_signature(a), event_signature(b))
        self.assertLess(s, FUZZY_THRESHOLD, f'fixture scores {s}: the old rule already catches it')

    def _run(self):
        call_command('detect_duplicates', '--fuzzy', '--auto-merge-threshold', '95')

    def _pending(self, a, b):
        return EventMatch.objects.filter(event_a__in=[a, b], event_b__in=[a, b], status='pending').exists()

    def test_the_same_title_on_the_same_day_is_flagged_even_when_the_venue_text_differs(self):
        a = self._ev('PIÑATA POP VOL. 5', 'POSTA', venue='Piñata Pop', city='CDMX')
        b = self._ev('PIÑATA POP VOL. 5', 'POSTB', venue='Main Hall Guapa',
                     address='Av. Insurgentes Sur 1391', city='Ciudad de México')
        self._assert_the_old_rule_misses(a, b)
        self._run()
        self.assertTrue(self._pending(a, b))

    def test_the_wide_net_never_merges_by_itself(self):
        a = self._ev('Happy Hour', 'POSTA', venue='Bar Uno', address='Tonalá 23', city='Roma Norte')
        b = self._ev('Happy Hour', 'POSTB', venue='Cantina Dos', address='Av. Juárez 70', city='Centro')
        self._assert_the_old_rule_misses(a, b)
        self._run()
        self.assertTrue(self._pending(a, b))
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)

    def test_same_place_same_day_with_matching_lineups_is_flagged(self):
        # Owner 2026-12-02: place alone is not enough; matching artist
        # lineups are primary evidence.
        a = self._ev(None, 'POSTA', venue='Savaya', artist='Diplo')
        b = self._ev(None, 'POSTB', venue='Savaya Bali', artist='Diplo')
        self._run()
        self.assertTrue(self._pending(a, b))

    def test_same_place_same_day_same_start_time_without_primary_is_left_alone(self):
        # Owner 2026-12-02: place + clock are supporting only. Unrelated
        # titles at one room with the same start time must not merge.
        a = self._ev('This Week', 'POSTA', venue='High Fidelity Sound Bar', start_time='07:00 PM')
        b = self._ev('Menu at High Fidelity', 'POSTB', venue='High Fidelity Sound Bar', start_time='07:00 PM')
        self._run()
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)
        self.assertEqual(EventMatch.objects.count(), 0)

    def test_two_different_shows_at_one_venue_are_left_alone(self):
        a = self._ev('Indietanzbar', 'POSTA', venue='Bohnengold', start_time='11:00 PM')
        b = self._ev('Booze Night', 'POSTB', venue='Bohnengold', start_time='07:00 PM')
        self._run()
        self.assertEqual(EventMatch.objects.count(), 0)

    def test_the_venues_own_name_in_both_titles_is_not_a_similar_title(self):
        # Rehearsal on production data, 2026-09-18: these two different
        # nights were flagged as "similar titles" only because both titles
        # end in the venue's name. At one place, the place's name is not
        # evidence; what is left of the titles has to agree.
        a = self._ev('Indietanzbar at Bohnengold', 'POSTA', venue='Bohnengold', start_time='11:00 PM')
        b = self._ev('Booze Night at Bohnengold', 'POSTB', venue='Bohnengold', start_time='07:00 PM')
        self._run()
        self.assertEqual(EventMatch.objects.count(), 0)

    def test_a_real_loose_match_at_one_place_still_flags(self):
        a = self._ev('Dekmantel x Potato Head with Ogazón', 'POSTA', venue='Potato Head', start_time='04:00 PM')
        b = self._ev('Dekmantel x Potato Head Bali', 'POSTB', venue='Potato Head Beach Club', start_time='05:00 PM')
        self._run()
        self.assertTrue(self._pending(a, b))

    def test_a_title_that_is_only_a_subset_is_not_the_same_title(self):
        # token_set_ratio says 100 for a subset; the wide net must not.
        a = self._ev('Kvadrat', 'POSTA', venue='Showroom One', start_time='10:00 AM')
        b = self._ev('High Tide, Kvadrat, Billings, Henrybuilt', 'POSTB', venue='Design Fair', start_time='06:00 PM')
        self._run()
        self.assertEqual(EventMatch.objects.count(), 0)

    def test_the_same_title_a_week_apart_is_not_flagged(self):
        a = self._ev('Techno Tuesday', 'POSTA', venue='Oxi')
        b = self._ev('Techno Tuesday', 'POSTB', venue='Oxi Club', day=self.day + timedelta(days=7))
        self._run()
        self.assertFalse(self._pending(a, b))

    def test_the_day_is_the_local_day(self):
        # A date-only row sits at local midnight; an evening row of the SAME
        # local day is already the next day in UTC. Same day for a visitor.
        a = self._ev('Noche de Cumbia', 'POSTA', venue='Foro Uno', address='Tonalá 23', city='Roma', hour=0)
        b = self._ev('Noche de Cumbia', 'POSTB', venue='Salón Los Ángeles', address='Lerdo 206', city='Guerrero', hour=21)
        self._assert_the_old_rule_misses(a, b)
        self._run()
        self.assertTrue(self._pending(a, b))

    def test_an_owner_verdict_is_never_reopened(self):
        a = self._ev('PIÑATA POP VOL. 5', 'POSTA', venue='Piñata Pop')
        b = self._ev('PIÑATA POP VOL. 5', 'POSTB', venue='Main Hall Guapa')
        lo, hi = sorted((a, b), key=lambda e: e.id)
        EventMatch.objects.create(event_a=lo, event_b=hi, score=85, match_type='fuzzy',
                                  status='rejected', reviewed_at=timezone.now())
        self._run()
        self.assertEqual(EventMatch.objects.get(event_a=lo, event_b=hi).status, 'rejected')

    def _visible(self, *events):
        alive = []
        for e in events:
            e.refresh_from_db()
            if not e.suppressed:
                alive.append(e)
        return alive

    def test_poppy_lounge_workshop_cluster_auto_merges(self):
        # Leftover titles agree on "workshop" for the first two; the third
        # card needs the same distinctive title (place+clock alone is not
        # primary — owner 2026-12-02).
        a = self._ev('Paint & Sound Workshop', 'POP1', venue='Poppy Lounge',
                     start_time='6:00 PM')
        b = self._ev('Workshop at Poppy Wellness Lounge', 'POP2',
                     venue='Poppy Wellness Lounge', start_time='6:00 PM')
        c = self._ev('Paint Sound Workshop', 'POP3', venue='Poppy Wellness Lounge',
                     start_time='6:00 PM')
        self._run()
        self.assertEqual(len(self._visible(a, b, c)), 1)

    def test_tonala_vintage_bazaar_needs_primary_not_place_and_clock(self):
        # Owner 2026-12-02: four differently titled promos at Tonalá 308
        # with the same 11am start. Place+clock alone must not collapse
        # unrelated titles; "Adiós clóset" stays separate from soft
        # leftover-title cousins among the vintage cards.
        rows = [
            self._ev('Las joyitas de Otoño Vintage Market', 'BAZ1',
                     venue=None, address='Tonalá 308', start_time='11:00 AM'),
            self._ev('Bazar de Ropa Segunda Mano y Vintage', 'BAZ2',
                     venue=None, address='Tonalá 308', start_time='11:00 AM'),
            self._ev('Paraíso Vintage', 'BAZ3',
                     venue=None, address='Tonalá 308', start_time='11:00 AM'),
            self._ev('Adiós clóset', 'BAZ4',
                     venue=None, address='Tonalá 308 Roma Sur', start_time='11:00 AM'),
        ]
        self._run()
        visible = self._visible(*rows)
        self.assertGreaterEqual(len(visible), 2)
        self.assertIn(rows[3], visible)

    def test_alex_isley_ocr_typo_at_the_same_club_auto_merges(self):
        # Owner screenshot 2026-09-22: "Alexis Ley" vs "Alex Isley at Blue
        # Note LA" — same artist, same room; the extractor misspelled the name.
        a = self._ev('Alexis Ley', 'ALX1', venue='Blue Note')
        b = self._ev('Alex Isley at Blue Note LA', 'ALX2', venue='Blue Note LA')
        self._run()
        self.assertEqual(len(self._visible(a, b)), 1)

    def test_near_titles_on_the_same_day_are_flagged_even_when_the_venue_differs(self):
        # Owner 2026-09-22 loosened title match so "Sunset Rave at Foro" /
        # "Sunset Rave Night" could flag. Owner 2026-12-13: a shared phrase
        # that is only part of the titles is not a duplicate unless flyer,
        # venue, or lineup agree. These cores are "sunset rave" /
        # "sunset rave night" at two rooms, with no flyer or lineup, so
        # the later rule keeps the pair off the review page. The same
        # whole title at two rooms still flags (Happy Hour above).
        a = self._ev('Sunset Rave at Foro', 'RAV1', venue='Foro Uno',
                     address='Tonalá 23', city='Roma')
        b = self._ev('Sunset Rave Night', 'RAV2', venue='Main Hall Guapa',
                     address='Av. Insurgentes Sur 1391', city='Ciudad de México')
        self._assert_the_old_rule_misses(a, b)
        self._run()
        self.assertFalse(self._pending(a, b))
        self.assertEqual(EventMatch.objects.count(), 0)

    def test_word_order_titles_at_one_place_auto_merge(self):
        # Title cores ("cumbia night" / "noche cumbia") sort ~75 — may
        # clear the fused bar after venue-suffix stripping (2026-12-07).
        # Same room, same day, no conflicting times: still one event.
        a = self._ev('Cumbia Night', 'CUM1', venue='Salón Los Ángeles')
        b = self._ev('Noche de Cumbia', 'CUM2', venue='Salon Los Angeles')
        self._run()
        self.assertEqual(len(self._visible(a, b)), 1)

    def test_the_same_flyer_on_the_same_day_is_flagged_even_when_text_differs(self):
        # Image matching: two posts of one artwork, titles and rooms disagree.
        # FLAG only — a shared template at two venues is a human decision.
        # Measured 2026-09-19: about 3 in 100 candidates share artwork.
        h = 'a1b2c3d4e5f60718'
        a = self._ev('Workshop One', 'FLY1', venue='Studio A', image_dhash=h)
        b = self._ev('Something Else Entirely', 'FLY2', venue='Hall B',
                     address='Insurgentes 1391', city='CDMX', image_dhash=h)
        self._assert_the_old_rule_misses(a, b)
        self._run()
        self.assertTrue(self._pending(a, b))
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)

    def test_the_same_flyer_at_the_same_place_keeps_the_fuller_row(self):
        # Owner 2026-11-14: same artwork, same room — pick the flyer that
        # extracted more text. A shared template at TWO rooms still flags
        # (test above). Times must not conflict.
        h = 'a1b2c3d4e5f60718'
        thin = self._ev('Night', 'FLY1', venue='Studio A',
                        address='Tonalá 23', city='Roma', image_dhash=h)
        full = self._ev('All-night workshop with a long lineup', 'FLY2',
                        venue='Studio A', address='Tonalá 23', city='Roma',
                        image_dhash=h)
        self._assert_the_old_rule_misses(thin, full)
        self._run()
        self.assertEqual(len(self._visible(thin, full)), 1)
        thin.refresh_from_db(); full.refresh_from_db()
        hidden = thin if thin.suppressed else full
        kept = full if thin.suppressed else thin
        self.assertEqual(hidden.canonical_id, kept.id)
        self.assertEqual(kept.id, full.id)

    def test_the_same_flyer_at_one_place_with_clashing_times_stays_queued(self):
        h = 'a1b2c3d4e5f60718'
        a = self._ev('Matinee', 'FLY1', venue='Studio A', address='Tonalá 23',
                     city='Roma', image_dhash=h, start_time='05:00 PM')
        b = self._ev('Late set with a long extra lineup', 'FLY2',
                     venue='Studio A', address='Tonalá 23', city='Roma',
                     image_dhash=h, start_time='10:00 PM')
        self._run()
        self.assertTrue(self._pending(a, b))
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)

    def test_near_identical_flyer_hashes_still_flag(self):
        # 3 bits: JPEG recompress / resize stay inside 6 (test_imagehash).
        # Patterned base — all-zero dhashes are treated as blank/unusable.
        base = '0123456789abcdef'
        a = self._ev('Alpha Night', 'NEAR1', venue='Club Uno',
                     image_dhash=base)
        b = self._ev('Beta Party', 'NEAR2', venue='Club Dos',
                     address='Juárez 70', image_dhash=self._flip_bits(base, 3))
        self._assert_the_old_rule_misses(a, b)
        self._run()
        self.assertTrue(self._pending(a, b))

    def test_distinct_flyer_hashes_are_left_alone(self):
        # Outer near band (28 bits): past the mid-band (≤18) that needs no
        # second signal, still inside DHASH_NEAR_BITS (34). Titles and rooms
        # disagree → still no match. Do not raise the 34-bit bar alone
        # (random 64-bit dhashes centre near 32).
        base = '0123456789abcdef'
        a = self._ev('Alpha Night', 'FAR1', venue='Club Uno',
                     image_dhash=base)
        b = self._ev('Beta Party', 'FAR2', venue='Club Dos',
                     address='Juárez 70',
                     image_dhash=self._flip_bits(base, 28))
        self._run()
        self.assertEqual(EventMatch.objects.count(), 0)

    def test_koi_style_midband_flyers_alone_do_not_queue(self):
        # Owner 2026-12-02 / LAF-140 overrides 2026-11-28 mid-band shortcut:
        # soft flyer similarity without title or lineup must not create an
        # EventMatch (Robert Glasper vs MACHINE Club Tee Gee false 80%).
        base = '0123456789abcdef'
        a = self._ev('Kids of Immigrants', 'KOIM1', venue='Hall One',
                     address='One 1', city='LA',
                     image_dhash=base)
        b = self._ev('Small Business Saturday', 'KOIM2', venue='Hall Two',
                     address='Two 2', city='LA',
                     image_dhash=self._flip_bits(base, 14))
        self._assert_the_old_rule_misses(a, b)
        self._run()
        self.assertEqual(EventMatch.objects.count(), 0)

    def test_the_same_flyer_a_week_apart_is_not_flagged(self):
        # Same image on another day is a series, not a duplicate.
        h = 'a1b2c3d4e5f60718'
        a = self._ev('Weekly', 'SER1', venue='Oxi', image_dhash=h)
        b = self._ev('Weekly', 'SER2', venue='Oxi Club',
                     day=self.day + timedelta(days=7), image_dhash=h)
        self._run()
        self.assertFalse(self._pending(a, b))

    @staticmethod
    def _flip_bits(hex_hash, n):
        """Flip the lowest n bits so tests can seed a known Hamming distance."""
        value = int(hex_hash, 16)
        for i in range(n):
            value ^= (1 << i)
        return f'{value:016x}'

    def test_jazz_night_near_frames_place_alone_do_not_queue(self):
        # Owner fixture similar-jazz-night-pair.png (~34 bits). Same room is
        # supporting only (2026-12-02): without title or lineup overlap the
        # near-flyer band must not create EventMatch.
        base = '0123456789abcdef'
        a = self._ev('Jazz Nights', 'JAZZ1', venue='Zulua',
                     address='Calle 10', city='CDMX',
                     image_dhash=base)
        b = self._ev('Zulua Group, David Cultura', 'JAZZ2', venue='Zulua',
                     address='Calle 10', city='CDMX',
                     image_dhash=self._flip_bits(base, 34))
        self._assert_the_old_rule_misses(a, b)
        self._run()
        self.assertEqual(EventMatch.objects.count(), 0)

    def test_jazz_night_near_frames_with_similar_slogans_can_merge(self):
        # Same fixture, but titles keep the long similar overlays — safe to
        # merge when place + times agree (same_room path over FUZZY_THRESHOLD).
        base = '0123456789abcdef'
        a = self._ev('Live jazz every monday btw at Zulua', 'JAZZ1',
                     venue='Zulua', address='Calle 10', city='CDMX',
                     image_dhash=base)
        b = self._ev('Live jazz every monday night at Zulua', 'JAZZ2',
                     venue='Zulua', address='Calle 10', city='CDMX',
                     image_dhash=self._flip_bits(base, 34))
        self._run()
        self.assertEqual(len(self._visible(a, b)), 1)

    def test_wegood_template_cousins_without_title_overlap_do_not_queue(self):
        # Owner fixture similar-wegood-pair.png (~28 bits). Different slogans
        # and no shared lineup: mid/near flyer + same place is not enough
        # after 2026-12-02 (precision over recall / LAF-140).
        base = '0123456789abcdef'
        a = self._ev('Care without a cover charge', 'WG1',
                     venue='The Walkgood Yard', address='Yard 12', city='LA',
                     image_dhash=base)
        b = self._ev('Room to breathe at the yard', 'WG2',
                     venue='The Walkgood Yard', address='Yard 12', city='LA',
                     image_dhash=self._flip_bits(base, 28))
        self._assert_the_old_rule_misses(a, b)
        self._run()
        self.assertEqual(EventMatch.objects.count(), 0)

    def test_koi_flagship_untimed_brand_night_is_not_queued_without_primary(self):
        # Owner 2026-12-02 overrides 2026-11-28 place+day queue: Kids of
        # Immigrants vs Small Business Saturday at KOI Flagship with
        # different flyers and no lineup overlap is not a candidate.
        a = self._ev('Kids of Immigrants', 'KOI1', venue='KOI Flagship',
                     address='1201 S Broadway', city='Los Angeles')
        b = self._ev('Small Business Saturday', 'KOI2', venue='KOI Flagship',
                     address='1201 S Broadway', city='Los Angeles')
        self._assert_the_old_rule_misses(a, b)
        self._run()
        self.assertEqual(EventMatch.objects.count(), 0)

    def test_near_hash_without_title_or_lineup_is_not_a_match(self):
        # Random 64-bit dhashes centre near 32 bits. Raising the bit bar
        # alone would flag unrelated dark club photos — require title or
        # lineup support (place alone is not enough).
        base = '0123456789abcdef'
        a = self._ev('Alpha Night', 'RND1', venue='Club Uno',
                     address='One 1', city='Berlin',
                     image_dhash=base)
        b = self._ev('Beta Party', 'RND2', venue='Club Dos',
                     address='Two 2', city='Berlin',
                     image_dhash=self._flip_bits(base, 32))
        self._run()
        self.assertEqual(EventMatch.objects.count(), 0)

    def test_midband_flyer_with_soft_title_overlap_does_not_queue(self):
        # Soft slogan overlap (~44 token_set, old NEAR_FLYER_TITLE_SIM)
        # is not distinctive primary — mid flyer must not rescue it.
        base = '0123456789abcdef'
        a = self._ev('Care without a cover charge', 'MJ1', venue='Hall One',
                     address='One 1', city='LA', image_dhash=base)
        b = self._ev('Room to breathe at the yard', 'MJ2', venue='Hall Two',
                     address='Two 2', city='LA',
                     image_dhash=self._flip_bits(base, 14))
        self._assert_the_old_rule_misses(a, b)
        self._run()
        self.assertEqual(EventMatch.objects.count(), 0)

    def test_midband_flyer_with_distinctive_titles_still_queues(self):
        # Mid Hamming + real title primary still reaches review (across
        # rooms so place cannot carry the pair alone).
        base = '0123456789abcdef'
        a = self._ev('Live jazz every monday night', 'MJ3', venue='Hall One',
                     address='One 1', city='LA', image_dhash=base)
        b = self._ev('Live jazz every monday night', 'MJ4', venue='Hall Two',
                     address='Two 2', city='LA',
                     image_dhash=self._flip_bits(base, 14))
        self._run()
        self.assertTrue(self._pending(a, b))
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)

    def test_airliner_bar_vs_the_airliner_reflections_is_caught(self):
        # Owner 2026-11-28: REFLECTIONS vs REFLECTIONS NIGHT OF DANCE with
        # venue spelling "Airliner Bar" / "The Airliner". Article-stripped
        # place match + leftover titles clear same_place_similar_title.
        # Disagreeing artists (owner 2026-12-02) block auto-merge — queue
        # for review instead of hiding one bill behind the other.
        a = self._ev('REFLECTIONS', 'REF1', venue='Airliner Bar',
                     artist='A', city='Los Angeles')
        b = self._ev('REFLECTIONS NIGHT OF DANCE', 'REF2', venue='The Airliner',
                     artist='B', city='Los Angeles')
        self._assert_the_old_rule_misses(a, b)
        self._run()
        self.assertTrue(self._pending(a, b))
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)

    def test_echoplex_is_not_the_echo(self):
        # Guard: Echoplex is not Echo. Raw "The Echoplex" vs "The Echo"
        # scores 80; after article strip it is ~67 and must stay distinct
        # when titles also disagree, including at the 85 name bar
        # (owner 2026-12-20). No shared house number.
        a = self._ev('Matinee Set', 'ECH1', venue='The Echoplex',
                     city='Los Angeles')
        b = self._ev('Evening Bill', 'ECH2', venue='The Echo',
                     city='Los Angeles')
        self._run()
        self.assertEqual(EventMatch.objects.count(), 0)
