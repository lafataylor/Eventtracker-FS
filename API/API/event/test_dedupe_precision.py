"""Precision-over-recall duplicate criteria (owner 2026-12-02).

City + overlapping dates filter candidates only. A pair needs primary
evidence (same flyer within MATCH bits, distinctive titles, or matching
artist lineups). Mid/near flyer similarity alone is not enough — title
or lineup must support it (LAF-140). Venue / start time / genre /
Instagram account only support. Blank or solid flyer hashes are ignored.
"""
from datetime import date, datetime, time, timedelta

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from c_admin.models import Account
from event.dedupe import (
    FUZZY_THRESHOLD,
    candidate_pair_score,
    comparison_name,
    distinctive_titles,
    event_signature,
    matching_artists,
    pair_reason,
    pair_reason_chips,
    primary_signals,
    score_pair,
    similar_flyer,
    title_cores,
    usable_dhash,
    wide_net_merge_score,
    wide_net_reason,
)
from event.fixture_dates import upcoming_local_day
from event.models import Event, EventMatch, Venue


def _flip_bits(hex_hash, n):
    value = int(hex_hash, 16)
    for i in range(n):
        value ^= (1 << i)
    return f'{value:016x}'


class UsableDhashTests(TestCase):
    def test_solid_blank_hashes_are_unusable(self):
        self.assertFalse(usable_dhash(None))
        self.assertFalse(usable_dhash(''))
        self.assertFalse(usable_dhash('0000000000000000'))
        self.assertFalse(usable_dhash('ffffffffffffffff'))
        self.assertFalse(usable_dhash('abc'))  # wrong length

    def test_patterned_hash_is_usable(self):
        self.assertTrue(usable_dhash('0123456789abcdef'))
        self.assertTrue(usable_dhash('a1b2c3d4e5f60718'))


class PrimaryEvidenceUnitTests(TestCase):
    def _sig(self, **kw):
        base = dict(
            id=1, name='', artist='', venue='', venue_name='',
            date=date(2026, 12, 5), local_date=date(2026, 12, 5),
            poster=7, start_time='', image_dhash=None,
            city_metros=frozenset({'Los Angeles'}), is_event=True,
        )
        base.update(kw)
        return base

    def test_place_and_time_alone_are_not_primary(self):
        a = self._sig(id=1, name='kids of immigrants', venue_name='koi flagship',
                      venue='koi flagship 1201 s broadway', start_time='')
        b = self._sig(id=2, name='small business saturday', venue_name='koi flagship',
                      venue='koi flagship 1201 s broadway', start_time='')
        self.assertEqual(primary_signals(a, b), frozenset())
        self.assertIsNone(wide_net_reason(a, b))
        self.assertIsNone(candidate_pair_score(a, b))

    def test_same_place_same_clock_with_unrelated_titles_is_not_a_candidate(self):
        a = self._sig(id=1, name='this week', venue_name='high fidelity',
                      venue='high fidelity sound bar', start_time='07:00 pm')
        b = self._sig(id=2, name='menu at high fidelity', venue_name='high fidelity',
                      venue='high fidelity sound bar', start_time='07:00 pm')
        self.assertIsNone(wide_net_reason(a, b))
        self.assertIsNone(candidate_pair_score(a, b))

    def test_venue_anchor_without_lineup_or_flyer_does_not_score(self):
        a = self._sig(id=1, name='', venue='tonala 308 eoma sur',
                      venue_name='bazaar', poster=7)
        b = self._sig(id=2, name='', venue='tonala 308, roma sur, mexico',
                      venue_name='bazaar', poster=7)
        self.assertEqual(score_pair(a, b), 0.0)

    def test_matching_artists_at_one_place_are_primary(self):
        a = self._sig(id=1, name='', artist='diplo, four tet',
                      venue_name='savaya', venue='savaya bali')
        b = self._sig(id=2, name='', artist='four tet, diplo',
                      venue_name='savaya', venue='savaya bali')
        self.assertTrue(matching_artists(a, b))
        self.assertIn('artists', primary_signals(a, b))
        self.assertGreaterEqual(score_pair(a, b), FUZZY_THRESHOLD)
        code, chips = pair_reason_chips('fuzzy', a, b)
        self.assertEqual(code, 'same_artists_same_place')
        self.assertEqual([c['id'] for c in chips], ['title', 'place'])

    def test_comma_separated_lineup_still_matches_subset_act(self):
        # Owner 2026-12-18 Bingewatch: rapidfuzz token_set_ratio on a
        # comma-joined lineup ("Bingewatch, Special Guests…") scores a
        # bare subset act around 35, under DISTINCT_ARTIST_SIM 70.
        from event.ingest import normalize_text
        a = self._sig(
            id=1,
            name=normalize_text('Bingewatch Birthday Party'),
            artist=normalize_text(
                'Bingewatch, Special Guests from Blind Tiger Fam'),
            venue_name=normalize_text('Sound Nightclub'),
            venue=normalize_text('Sound Nightclub'),
            start_time=normalize_text('10:00 PM'),
        )
        b = self._sig(
            id=2,
            name=normalize_text('Bingewatch Open to Close Birthday'),
            artist=normalize_text('Bingewatch'),
            venue_name=normalize_text('Sound Nightclub'),
            venue=normalize_text('Sound Nightclub'),
            start_time=normalize_text('10:00 PM'),
            poster=8,
        )
        self.assertTrue(matching_artists(a, b))
        self.assertEqual(wide_net_reason(a, b), 'same_artists_same_place')
        self.assertIsNotNone(candidate_pair_score(a, b))

    def test_instagram_handle_suffix_matches_stage_name(self):
        # Fourth public card: untitled row whose artist is the IG-style
        # handle Bingewatchmusic, same room as titled Bingewatch night.
        from event.ingest import normalize_text
        titled = self._sig(
            id=1,
            name=normalize_text('Bingewatch Birthday Party'),
            artist=normalize_text(
                'Bingewatch, Special Guests from Blind Tiger Fam'),
            venue_name=normalize_text('Sound Nightclub'),
            venue=normalize_text('Sound Nightclub'),
            start_time=normalize_text('10:00 PM'),
        )
        handle = self._sig(
            id=2,
            name='',
            artist=normalize_text('Bingewatchmusic'),
            venue_name=normalize_text('Sound Nightclub'),
            venue=normalize_text('Sound Nightclub'),
            start_time='',
            poster=8,
            image_dhash='9303ffff73629020',
        )
        self.assertTrue(matching_artists(titled, handle))
        self.assertEqual(
            wide_net_reason(titled, handle), 'same_artists_same_place')
        self.assertIsNotNone(candidate_pair_score(titled, handle))

    def test_unrelated_comma_lineups_at_one_place_still_miss(self):
        # Standing rule must not glue two different bills at one room
        # just because both use commas.
        from event.ingest import normalize_text
        a = self._sig(
            id=1,
            name=normalize_text('Friday Social'),
            artist=normalize_text('Diplo, Four Tet'),
            venue_name=normalize_text('Sound Nightclub'),
            venue=normalize_text('Sound Nightclub'),
            start_time=normalize_text('10:00 PM'),
        )
        b = self._sig(
            id=2,
            name=normalize_text('Bass Night'),
            artist=normalize_text('Skrillex, Fred again'),
            venue_name=normalize_text('Sound Nightclub'),
            venue=normalize_text('Sound Nightclub'),
            start_time=normalize_text('10:00 PM'),
            poster=8,
        )
        self.assertFalse(matching_artists(a, b))
        self.assertIsNone(wide_net_reason(a, b))
        self.assertIsNone(candidate_pair_score(a, b))

    def test_blank_flyer_hashes_do_not_count_as_similar(self):
        a = self._sig(id=1, name='alpha night', venue_name='club uno',
                      venue='club uno', image_dhash='0000000000000000')
        b = self._sig(id=2, name='beta party', venue_name='club dos',
                      venue='club dos two 2', image_dhash='0000000000000000')
        self.assertNotIn('flyer', primary_signals(a, b))
        self.assertIsNone(wide_net_reason(a, b))

    def test_midband_flyer_alone_is_not_primary(self):
        # LAF-140: mid Hamming without title/lineup must not light flyer
        # primary or wide-net similar_flyer.
        base = '0123456789abcdef'
        a = self._sig(id=1, name='robert glasper', venue_name='blue note',
                      venue='blue note los angeles', image_dhash=base)
        b = self._sig(id=2, name='machine club tee gee', venue_name='club tee gee',
                      venue='club tee gee eagle rock',
                      image_dhash=_flip_bits(base, 14))
        self.assertFalse(similar_flyer(a, b))
        self.assertNotIn('flyer', primary_signals(a, b))
        self.assertIsNone(wide_net_reason(a, b))
        self.assertIsNone(candidate_pair_score(a, b))

    def test_conflicting_artists_cut_fused_score_below_threshold(self):
        # Perfect titles + venue would clear 82; disagreeing lineups must cut.
        a = self._sig(id=1, name='friday social', artist='phase one',
                      venue_name='lokschuppen', venue='lokschuppen berlin')
        b = self._sig(id=2, name='friday social', artist='signals crew',
                      venue_name='lokschuppen', venue='lokschuppen berlin')
        self.assertLess(score_pair(a, b), FUZZY_THRESHOLD)

    def test_distinctive_titles_remain_primary_across_rooms(self):
        a = self._sig(id=1, name='pinata pop vol. 5', venue_name='pinata pop',
                      venue='pinata pop')
        b = self._sig(id=2, name='pinata pop vol. 5', venue_name='main hall',
                      venue='main hall guapa')
        self.assertIn('title', primary_signals(a, b))
        self.assertEqual(wide_net_reason(a, b), 'same_title')
        self.assertIsNotNone(candidate_pair_score(a, b))

    def test_shared_venue_suffix_does_not_inflate_title_primary(self):
        # Owner 2026-12-07 admin Duplicates: Ozomatli Live (Sun Dec 6 9pm)
        # vs Open Mic Mondays (Mon Dec 7 7pm) at Pappy & Harriet's showed
        # 82% Title+Place. Raw token_set on the full titles is ~74 because
        # both end in "at Pappy & Harriet's"; the distinctive cores
        # ("ozomatli live" / "open mic mondays") are ~28. Venue may support
        # but must not invent title primary; ±1 day is only a candidate
        # filter. This class must stay out of the review queue.
        from event.ingest import normalize_text
        a = self._sig(
            id=1,
            name=normalize_text("Ozomatli Live at Pappy & Harriet's"),
            venue_name=normalize_text("Pappy & Harriet's"),
            venue=normalize_text("Pappy & Harriet's"),
            date=date(2025, 12, 6), local_date=date(2025, 12, 6),
            start_time=normalize_text('9:00 pm'),
        )
        b = self._sig(
            id=2,
            name=normalize_text("Open Mic Mondays at Pappy & Harriet's"),
            venue_name=normalize_text("Pappy & Harriet's"),
            venue=normalize_text("Pappy & Harriet's"),
            date=date(2025, 12, 7), local_date=date(2025, 12, 7),
            start_time=normalize_text('7:00 pm'),
        )
        self.assertNotIn('title', primary_signals(a, b))
        self.assertEqual(score_pair(a, b), 0.0)
        self.assertIsNone(wide_net_reason(a, b))
        self.assertIsNone(candidate_pair_score(a, b))

    def test_true_title_twins_with_venue_suffix_still_match(self):
        # Same act, one title carries the room — stripping the venue must
        # not kill a real duplicate.
        from event.ingest import normalize_text
        a = self._sig(
            id=1,
            name=normalize_text("Ozomatli Live at Pappy & Harriet's"),
            venue_name=normalize_text("Pappy & Harriet's"),
            venue=normalize_text("Pappy & Harriet's"),
            date=date(2025, 12, 6), local_date=date(2025, 12, 6),
        )
        b = self._sig(
            id=2,
            name=normalize_text('Ozomatli Live'),
            venue_name=normalize_text("Pappy & Harriet's"),
            venue=normalize_text("Pappy & Harriet's"),
            date=date(2025, 12, 6), local_date=date(2025, 12, 6),
        )
        self.assertIn('title', primary_signals(a, b))
        self.assertGreaterEqual(score_pair(a, b), FUZZY_THRESHOLD)
        self.assertIsNotNone(candidate_pair_score(a, b))

    def test_brand_night_title_equal_to_venue_still_primary(self):
        # Antro Juan shape: the only "title" is the club name itself.
        # Venue-word strip leaves empty cores; brand-night exception must
        # keep the full titles so same-night promo twins still match.
        from event.ingest import normalize_text
        a = self._sig(
            id=1,
            name=normalize_text('Antro Juan'),
            venue_name=normalize_text('Antro Juan'),
            venue=normalize_text('Antro Juan'),
            start_time=normalize_text('10:00 PM'),
            city_metros=frozenset({'Mexico City'}),
        )
        b = self._sig(
            id=2,
            name=normalize_text('ANTRO JUAN'),
            venue_name=normalize_text('ANTRO JUAN'),
            venue=normalize_text('ANTRO JUAN'),
            start_time=normalize_text('10:00 PM'),
            city_metros=frozenset({'Mexico City'}),
        )
        self.assertEqual(title_cores(a, b), ('antro juan', 'antro juan'))
        self.assertIn('title', primary_signals(a, b))
        self.assertEqual(wide_net_reason(a, b), 'same_title_same_place')
        self.assertIsNotNone(candidate_pair_score(a, b))

    def test_blank_name_without_promoter_or_host_is_still_not_primary(self):
        # Dec-2 precision: place + clock + same account alone never
        # qualify. comparison_name must not invent a title from thin air.
        a = self._sig(
            id=1, name='', venue_name='koi flagship',
            venue='koi flagship 1201 s broadway', start_time='10:00 pm',
            poster=7, city_metros=frozenset({'Mexico City'}),
        )
        b = self._sig(
            id=2, name='', venue_name='koi flagship',
            venue='koi flagship 1201 s broadway', start_time='10:00 pm',
            poster=7, city_metros=frozenset({'Mexico City'}),
        )
        self.assertEqual(primary_signals(a, b), frozenset())
        self.assertIsNone(wide_net_reason(a, b))
        self.assertIsNone(candidate_pair_score(a, b))

    def test_sunday_night_partial_title_is_not_primary(self):
        # Owner 2026-12-13 Duplicates: "Sunday Night" at Il Salotto (9pm)
        # vs "PULSE Sunday Night at Vault Bali" at Vault Bali (10pm).
        # Different flyers and rooms. After venue-word strip the cores are
        # "sunday night" / "pulse sunday night"; token_sort is 80, so the
        # old same-title path queued a Title chip. Shared words are the
        # whole of one title and only part of the other. With no flyer,
        # venue, or lineup agreement that overlap is not a duplicate.
        from event.ingest import normalize_text
        a = self._sig(
            id=1,
            name=normalize_text('Sunday Night'),
            venue_name=normalize_text('Il Salotto'),
            venue=normalize_text('Il Salotto'),
            start_time=normalize_text('9:00 PM'),
            city_metros=frozenset({'Bali'}),
        )
        b = self._sig(
            id=2,
            name=normalize_text('PULSE Sunday Night at Vault Bali'),
            venue_name=normalize_text('Vault Bali'),
            venue=normalize_text('Vault Bali'),
            start_time=normalize_text('10:00 PM'),
            poster=8,
            city_metros=frozenset({'Bali'}),
        )
        self.assertEqual(title_cores(a, b), ('sunday night', 'pulse sunday night'))
        self.assertFalse(distinctive_titles(a, b))
        self.assertNotIn('title', primary_signals(a, b))
        self.assertEqual(score_pair(a, b), 0.0)
        self.assertIsNone(wide_net_reason(a, b))
        self.assertIsNone(candidate_pair_score(a, b))

    def test_same_whole_title_still_counts_across_venues(self):
        from event.ingest import normalize_text
        a = self._sig(
            id=1, name=normalize_text('Sunday Night'),
            venue_name=normalize_text('Il Salotto'),
            venue=normalize_text('Il Salotto'),
            city_metros=frozenset({'Bali'}),
        )
        b = self._sig(
            id=2, name=normalize_text('Sunday Night'),
            venue_name=normalize_text('Vault Bali'),
            venue=normalize_text('Vault Bali'),
            poster=8, city_metros=frozenset({'Bali'}),
        )
        self.assertTrue(distinctive_titles(a, b))
        self.assertEqual(wide_net_reason(a, b), 'same_title')
        self.assertIsNotNone(candidate_pair_score(a, b))

    def test_partial_title_plus_similar_flyer_queues_without_merge(self):
        # Owner 2026-12-13: a partial title plus one other similarity can
        # go to review. Flyer, lineup, and venue are not all required.
        from event.ingest import normalize_text
        base = '0123456789abcdef'
        a = self._sig(
            id=1, name=normalize_text('Sunday Night Session'),
            venue_name=normalize_text('Il Salotto'),
            venue=normalize_text('Il Salotto'),
            image_dhash=base, city_metros=frozenset({'Bali'}),
        )
        b = self._sig(
            id=2, name=normalize_text('PULSE Sunday Session'),
            venue_name=normalize_text('Vault Bali'),
            venue=normalize_text('Vault Bali'),
            image_dhash=_flip_bits(base, 14), poster=8,
            city_metros=frozenset({'Bali'}),
        )
        self.assertFalse(distinctive_titles(a, b))
        self.assertEqual(wide_net_reason(a, b), 'partial_title_review')
        self.assertIsNone(wide_net_merge_score('partial_title_review', a, b))
        score = candidate_pair_score(a, b)
        self.assertIsNotNone(score)
        self.assertLess(score, FUZZY_THRESHOLD)

    def test_partial_title_plus_shared_lineup_queues_without_merge(self):
        # Shared act token that is not a subset bill: matching_artists stays
        # under the 70 bar, lineups_share_some_names still fires. (A bare
        # "Diplo" vs "Diplo, Four Tet" is a true matching_artists hit once
        # commas are normalized — owner 2026-12-18.)
        from event.ingest import normalize_text
        a = self._sig(
            id=1, name=normalize_text('Sunday Night Session'),
            artist=normalize_text('Diplo, Four Tet'),
            venue_name=normalize_text('Il Salotto'),
            venue=normalize_text('Il Salotto'),
            city_metros=frozenset({'Bali'}),
        )
        b = self._sig(
            id=2, name=normalize_text('PULSE Sunday Session'),
            artist=normalize_text('Diplo, Skrillex'),
            venue_name=normalize_text('Vault Bali'),
            venue=normalize_text('Vault Bali'),
            poster=8, city_metros=frozenset({'Bali'}),
        )
        self.assertFalse(distinctive_titles(a, b))
        self.assertFalse(matching_artists(a, b))
        self.assertEqual(wide_net_reason(a, b), 'partial_title_review')
        self.assertIsNone(wide_net_merge_score('partial_title_review', a, b))
        score = candidate_pair_score(a, b)
        self.assertIsNotNone(score)
        self.assertLess(score, FUZZY_THRESHOLD)

    def test_partial_title_plus_same_venue_queues_without_merge(self):
        # Same venue is another similarity. Leftover sort here is under
        # the existing same-place similar-title bar, so this pair is the
        # looser review path, not an auto-merge.
        from event.ingest import normalize_text
        a = self._sig(
            id=1, name=normalize_text('Open Mic'),
            venue_name=normalize_text('Room'),
            venue=normalize_text('Room'),
            city_metros=frozenset({'Bali'}),
        )
        b = self._sig(
            id=2, name=normalize_text('Open Mic Mondays Late Show Special'),
            venue_name=normalize_text('Room'),
            venue=normalize_text('Room'),
            poster=8, city_metros=frozenset({'Bali'}),
        )
        self.assertFalse(distinctive_titles(a, b))
        self.assertEqual(wide_net_reason(a, b), 'partial_title_review')
        self.assertIsNone(wide_net_merge_score('partial_title_review', a, b))
        score = candidate_pair_score(a, b)
        self.assertIsNotNone(score)
        self.assertLess(score, FUZZY_THRESHOLD)

    def test_partial_title_with_no_other_similarity_stays_unflagged(self):
        from event.ingest import normalize_text
        base = '0123456789abcdef'
        partial_a = self._sig(
            id=1, name=normalize_text('Sunday Night Session'),
            venue_name=normalize_text('Il Salotto'),
            venue=normalize_text('Il Salotto'),
            city_metros=frozenset({'Bali'}),
        )
        partial_b = self._sig(
            id=2, name=normalize_text('PULSE Sunday Session'),
            venue_name=normalize_text('Vault Bali'),
            venue=normalize_text('Vault Bali'),
            poster=8, city_metros=frozenset({'Bali'}),
        )
        self.assertIsNone(candidate_pair_score(partial_a, partial_b))

        flyer_a = dict(partial_a, image_dhash=base, name=normalize_text('Alpha Night'))
        flyer_b = dict(partial_b, image_dhash=_flip_bits(base, 14),
                       name=normalize_text('Beta Party'))
        self.assertIsNone(candidate_pair_score(flyer_a, flyer_b))

        # Shared headliner token only — not a subset bill — so this is not
        # matching_artists / same_artists_same_place after comma normalize.
        lineup_a = dict(partial_a, artist=normalize_text('Diplo, Four Tet'),
                        name=normalize_text('Alpha Night'))
        lineup_b = dict(partial_b, artist=normalize_text('Diplo, Skrillex'),
                        name=normalize_text('Beta Party'))
        self.assertIsNone(candidate_pair_score(lineup_a, lineup_b))

        flyer_lineup_a = dict(
            partial_a, name=normalize_text('Alpha Night'),
            artist=normalize_text('Diplo, Four Tet'), image_dhash=base)
        flyer_lineup_b = dict(
            partial_b, name=normalize_text('Beta Party'),
            artist=normalize_text('Diplo, Skrillex'),
            image_dhash=_flip_bits(base, 14))
        self.assertIsNone(candidate_pair_score(flyer_lineup_a, flyer_lineup_b))

    def test_weak_shared_word_is_not_a_real_partial_title(self):
        # Owner 2026-12-13: Sundays / Brunch alone must not queue, even
        # with a somewhat similar flyer. No phrase list: one shared core
        # word is not a real partial title. Sunday Night / PULSE still
        # shares two words, and stays unflagged when nothing else agrees.
        from event.ingest import normalize_text
        base = '0123456789abcdef'
        pairs = [
            ('Bossa Nova Sundays', 'Cafe One',
             'Reggae Love Sundays', 'Cafe Two', 22),
            ('Mamma Ricotta Bloody Mary Brunch', 'Mamma Ricotta',
             'Hot Cakes Brunch', 'Hot Cakes', 20),
        ]
        for na, va, nb, vb, bits in pairs:
            with self.subTest(pair='%s vs %s' % (na, nb)):
                a = self._sig(
                    id=1, name=normalize_text(na),
                    venue_name=normalize_text(va), venue=normalize_text(va),
                    image_dhash=base)
                b = self._sig(
                    id=2, name=normalize_text(nb),
                    venue_name=normalize_text(vb), venue=normalize_text(vb),
                    image_dhash=_flip_bits(base, bits), poster=8)
                self.assertIsNone(wide_net_reason(a, b))
                self.assertIsNone(candidate_pair_score(a, b))

    def test_boxing_day_holiday_name_is_not_a_title_match(self):
        # Owner 2026-12-13: Boxing Day Bash (101664, Red Ruby) vs ELATION
        # 4th Anniversary Boxing Day Edition (104284, Desa Kitsune). The
        # titles share only the holiday name boxing + day, and the stored
        # flyers are 30 bits apart, inside the somewhat-similar band.
        # A holiday name is weak title evidence, like Sundays or Brunch,
        # so this pair must not queue. Sunday Night Session vs PULSE
        # Sunday Session still shares a real partial title and still queues.
        from event.ingest import normalize_text
        a = self._sig(
            id=101664,
            name=normalize_text('Boxing Day Bash - Resident Rumble Back to Back'),
            artist=normalize_text('Resident Rumble'),
            venue_name=normalize_text('Red Ruby'),
            venue=normalize_text(
                'Red Ruby Jl. Petitenget No. 919 Seminyak, Bali, Indonesia'),
            image_dhash='0d8e96cc9e273326',
            city_metros=frozenset({'Bali'}),
            date=date(2026, 12, 26), local_date=date(2026, 12, 26),
        )
        b = self._sig(
            id=104284,
            name=normalize_text('ELATION 4th Anniversary Boxing Day Edition'),
            artist=normalize_text('Elation'),
            venue_name=normalize_text('Desa Kitsune'),
            venue=normalize_text('Desa Kitsune'),
            poster=8,
            image_dhash='cdcd319487a448c3',
            city_metros=frozenset({'Bali'}),
            date=date(2026, 12, 26), local_date=date(2026, 12, 26),
        )
        self.assertEqual(
            title_cores(a, b),
            ('boxing day bash - resident rumble back to back',
             'elation 4th anniversary boxing day edition'))
        self.assertFalse(distinctive_titles(a, b))
        self.assertIsNone(wide_net_reason(a, b))
        self.assertIsNone(candidate_pair_score(a, b))

        # Act name plus a real event name, with Boxing Day also on one
        # side, is still a real partial title.
        base = '0123456789abcdef'
        real_a = self._sig(
            id=1,
            name=normalize_text('Resident Rumble Late Session Boxing Day'),
            venue_name=normalize_text('Red Ruby'),
            venue=normalize_text('Red Ruby'),
            image_dhash=base,
            city_metros=frozenset({'Bali'}),
        )
        real_b = self._sig(
            id=2,
            name=normalize_text('PULSE Resident Rumble Session'),
            venue_name=normalize_text('Desa Kitsune'),
            venue=normalize_text('Desa Kitsune'),
            poster=8,
            image_dhash=_flip_bits(base, 14),
            city_metros=frozenset({'Bali'}),
        )
        self.assertFalse(distinctive_titles(real_a, real_b))
        self.assertEqual(wide_net_reason(real_a, real_b), 'partial_title_review')
        self.assertIsNotNone(candidate_pair_score(real_a, real_b))


class PrecisionWideNetIntegrationTests(TestCase):
    def setUp(self):
        self.day = upcoming_local_day(6)
        self.acct = Account.objects.create(user='prec_acct', forLocation='Los Angeles')

    def _ev(self, name, post, venue=None, address=None, city='Los Angeles',
            start_time=None, artist=None, image_dhash=None, **kw):
        when = timezone.make_aware(datetime.combine(self.day, time(21, 0)))
        return Event.objects.create(
            name=name, shortcode=post, start_date=when, start_time=start_time,
            artist=artist, image_dhash=image_dhash,
            orig_link='https://www.instagram.com/p/%s/' % post,
            poster=self.acct, is_event=True, is_duplicate=False, suppressed=False,
            forLocation='Los Angeles',
            venue=Venue.objects.create(name=venue, address=address, city=city),
            **kw)

    def _run(self):
        call_command('detect_duplicates', '--fuzzy', '--auto-merge-threshold', '95')

    def test_koi_untimed_unrelated_titles_are_not_queued(self):
        a = self._ev('Kids of Immigrants', 'KOI1', venue='KOI Flagship',
                     address='1201 S Broadway')
        b = self._ev('Small Business Saturday', 'KOI2', venue='KOI Flagship',
                     address='1201 S Broadway')
        self._run()
        self.assertEqual(EventMatch.objects.count(), 0)

    def test_place_plus_clock_without_title_agreement_does_not_merge(self):
        a = self._ev('This Week', 'HF1', venue='High Fidelity Sound Bar',
                     start_time='07:00 PM')
        b = self._ev('Menu at High Fidelity', 'HF2', venue='High Fidelity Sound Bar',
                     start_time='07:00 PM')
        self._run()
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)
        self.assertEqual(EventMatch.objects.count(), 0)

    def test_matching_lineups_at_one_room_still_queue(self):
        a = self._ev(None, 'DIP1', venue='Savaya', artist='Diplo, Four Tet')
        b = self._ev(None, 'DIP2', venue='Savaya Bali', artist='Four Tet, Diplo')
        self._run()
        self.assertTrue(
            EventMatch.objects.filter(
                event_a__in=[a, b], event_b__in=[a, b], status='pending').exists())

    def test_patterned_same_flyer_still_flags(self):
        h = 'a1b2c3d4e5f60718'
        a = self._ev('Workshop One', 'FLY1', venue='Studio A', image_dhash=h)
        b = self._ev('Something Else Entirely', 'FLY2', venue='Hall B',
                     address='Insurgentes 1391', city='CDMX', image_dhash=h)
        self._run()
        self.assertTrue(
            EventMatch.objects.filter(
                event_a__in=[a, b], event_b__in=[a, b], status='pending').exists())

    def test_glasper_vs_machine_club_midband_flyer_does_not_queue(self):
        # Owner screenshot false 80% Flyer pair (LAF-140): Robert Glasper
        # Blue Note LA vs MACHINE Club Tee Gee (flyer says Thu Nov 5).
        # Mid-band Hamming + unrelated titles/venues must not EventMatch.
        base = '0123456789abcdef'
        a = self._ev('Robert Glasper', 'GLAS1', venue='Blue Note Los Angeles',
                     address='1031 N Vine St', city='Los Angeles',
                     artist='Robert Glasper', image_dhash=base)
        b = self._ev('MACHINE Club Tee Gee', 'MACH1', venue='Club Tee Gee',
                     address='1720 N Vermont Ave', city='Los Angeles',
                     artist='Tee Gee', image_dhash=_flip_bits(base, 14))
        self._run()
        self.assertEqual(EventMatch.objects.count(), 0)

    def test_owner_false_flyer_pairs_do_not_queue(self):
        # More owner 80% Flyer falses (2026-12-02): unrelated titles/rooms
        # with only mid/near artwork collision.
        cases = [
            ('Sam Kinison', 'Zebulon', 'Stolen Nova', 'Zebulon Annex',
             'KIN1', 'NOV1', 16),
            ('Reggae Love Sundays', 'Cafe One', 'Two Step Tuesday',
             'Club Tee Gee', 'REG2', 'TST1', 18),
            # Owner follow-up 2026-12-02 ("sooo obvious"):
            ('OLOLO Vinyl Night', 'OLOLO', 'Sunset Music Session',
             'Sunset Club', 'OLO1', 'SUN1', 15),
            ('Go Mammi Pilates', 'Go Mammi', 'Gita Studio Wellness',
             'Gita Studio', 'GOM1', 'GIT1', 19),
        ]
        base = '0123456789abcdef'
        for i, (na, va, nb, vb, pa, pb, bits) in enumerate(cases):
            with self.subTest(pair='%s vs %s' % (na, nb)):
                EventMatch.objects.all().delete()
                Event.objects.all().delete()
                Venue.objects.all().delete()
                a = self._ev(na, pa, venue=va, address='%s %s' % (va, i + 1),
                             image_dhash=base)
                b = self._ev(nb, pb, venue=vb,
                             address='%s %s' % (vb, i + 50),
                             image_dhash=_flip_bits(base, bits))
                self._run()
                self.assertEqual(EventMatch.objects.count(), 0)

    def test_weak_shared_title_word_with_midband_flyer_stays_unflagged(self):
        # Owner 2026-12-13: a shared word like Sundays or Brunch is not a
        # real partial title. Even with a somewhat similar flyer these
        # pairs stay off the review page.
        cases = [
            ('Bossa Nova Sundays', 'Cafe One', 'Reggae Love Sundays',
             'Cafe Two', 'BOS1', 'REG1', 22),
            ('Mamma Ricotta Bloody Mary Brunch', 'Mamma Ricotta',
             'Hot Cakes Brunch', 'Hot Cakes', 'MAM1', 'HOT1', 20),
        ]
        base = '0123456789abcdef'
        for i, (na, va, nb, vb, pa, pb, bits) in enumerate(cases):
            with self.subTest(pair='%s vs %s' % (na, nb)):
                EventMatch.objects.all().delete()
                Event.objects.all().delete()
                Venue.objects.all().delete()
                a = self._ev(na, pa, venue=va, address='%s %s' % (va, i + 1),
                             image_dhash=base)
                b = self._ev(nb, pb, venue=vb,
                             address='%s %s' % (vb, i + 50),
                             image_dhash=_flip_bits(base, bits))
                self._run()
                self.assertEqual(EventMatch.objects.count(), 0)
                self.assertEqual(
                    Event.objects.filter(suppressed=True).count(), 0)

    def test_midband_flyer_with_matching_lineup_still_queues(self):
        base = '0123456789abcdef'
        a = self._ev('Friday Social', 'LIN1', venue='Hall One',
                     address='One 1', artist='Phase One, Signals',
                     image_dhash=base)
        b = self._ev('Signals Night', 'LIN2', venue='Hall Two',
                     address='Two 2', artist='Signals, Phase One',
                     image_dhash=_flip_bits(base, 12))
        self._run()
        self.assertTrue(
            EventMatch.objects.filter(
                event_a__in=[a, b], event_b__in=[a, b], status='pending').exists())

    def test_rejected_verdict_is_not_reopened_when_score_would_still_match(self):
        a = self._ev('Happy Hour', 'HA', venue='Bar Uno', address='Tonalá 23')
        b = self._ev('Happy Hour', 'HB', venue='Cantina Dos', address='Juárez 70')
        lo, hi = sorted((a, b), key=lambda e: e.id)
        EventMatch.objects.create(
            event_a=lo, event_b=hi, score=85, match_type='fuzzy',
            status='rejected', reviewed_at=timezone.now())
        self._run()
        self.assertEqual(
            EventMatch.objects.get(event_a=lo, event_b=hi).status, 'rejected')

    def test_pappy_ozomatli_vs_open_mic_adjacent_days_not_queued(self):
        # Owner 2026-12-07: different nights, different shows, shared
        # "at Pappy & Harriet's" suffix must not create a pending pair.
        when_a = timezone.make_aware(datetime.combine(
            self.day, time(21, 0)))
        when_b = timezone.make_aware(datetime.combine(
            self.day + timedelta(days=1), time(19, 0)))
        venue = Venue.objects.create(
            name="Pappy & Harriet's", address='17829 Pioneertown Rd',
            city='Los Angeles')
        a = Event.objects.create(
            name="Ozomatli Live at Pappy & Harriet's", shortcode='OZOM1',
            start_date=when_a, start_time='9:00 PM',
            orig_link='https://www.instagram.com/p/OZOM1/',
            poster=self.acct, is_event=True, is_duplicate=False,
            suppressed=False, forLocation='Los Angeles', venue=venue)
        b = Event.objects.create(
            name="Open Mic Mondays at Pappy & Harriet's", shortcode='OPEN1',
            start_date=when_b, start_time='7:00 PM',
            orig_link='https://www.instagram.com/p/OPEN1/',
            poster=self.acct, is_event=True, is_duplicate=False,
            suppressed=False, forLocation='Los Angeles', venue=venue)
        self._run()
        self.assertEqual(EventMatch.objects.count(), 0)
        self.assertEqual(
            EventMatch.objects.filter(
                event_a__in=[a, b], event_b__in=[a, b]).count(), 0)

    def test_pappy_ozomatli_vs_open_mic_same_day_not_queued(self):
        # Same shared-suffix trap on one local day must not take the
        # wide-net same_title shortcut either.
        a = self._ev("Ozomatli Live at Pappy & Harriet's", 'OZOM2',
                     venue="Pappy & Harriet's", start_time='9:00 PM')
        b = self._ev("Open Mic Mondays at Pappy & Harriet's", 'OPEN2',
                     venue="Pappy & Harriet's", start_time='7:00 PM')
        self._run()
        self.assertEqual(EventMatch.objects.count(), 0)
        self.assertFalse(
            EventMatch.objects.filter(
                event_a__in=[a, b], event_b__in=[a, b]).exists())

    def test_antro_juan_blank_name_promoter_host_same_night_merges(self):
        # Owner 2026-12-07: three CDMX listings (98570/98582/98594), same
        # Thu 10pm night, name/artist/dhash all null, different photos and
        # shortcodes. Visible "titles" were promoter/host/poster fallbacks.
        # Must collapse (or at least pair) once promoter/host feed the
        # comparison title and brand-night cores stay.
        acct = Account.objects.create(user='antro_juan', forLocation='Mexico City')
        when = timezone.make_aware(datetime.combine(self.day, time(22, 0)))
        v1 = Venue.objects.create(name='Antro Juan', city='Mexico City')
        v2 = Venue.objects.create(name='ANTRO JUAN', city='Mexico City')
        a = Event.objects.create(
            name=None, promoter='Antro Juan', host=None, shortcode='DgNf5HwoAoH',
            start_date=when, start_time='10:00 PM', image_dhash=None,
            orig_link='https://www.instagram.com/p/DgNf5HwoAoH/',
            poster=acct, is_event=True, is_duplicate=False, suppressed=False,
            forLocation='Mexico City', venue=v1)
        b = Event.objects.create(
            name=None, promoter='ANTRO JUAN', host=None, shortcode='DgJzudYlouI',
            start_date=when, start_time='10:00 PM', image_dhash=None,
            orig_link='https://www.instagram.com/p/DgJzudYlouI/',
            poster=acct, is_event=True, is_duplicate=False, suppressed=False,
            forLocation='Mexico City', venue=v2)
        c = Event.objects.create(
            name=None, promoter=None, host='Antro Juan', shortcode='DgNfwFmoHro',
            start_date=when, start_time='10:00 PM', image_dhash=None,
            orig_link='https://www.instagram.com/p/DgNfwFmoHro/',
            poster=acct, is_event=True, is_duplicate=False, suppressed=False,
            forLocation='Mexico City', venue=v1)
        self.assertEqual(comparison_name(a), 'antro juan')
        self.assertEqual(comparison_name(b), 'antro juan')
        self.assertEqual(comparison_name(c), 'antro juan')
        self._run()
        visible = Event.objects.filter(
            id__in=[a.id, b.id, c.id], suppressed=False, is_duplicate=False)
        self.assertEqual(visible.count(), 1)
        self.assertEqual(Event.objects.filter(
            id__in=[a.id, b.id, c.id], suppressed=True).count(), 2)

    def test_sunday_night_vs_pulse_is_not_queued(self):
        # Same owner pair as the unit test, through detect_duplicates.
        when_a = timezone.make_aware(datetime.combine(self.day, time(21, 0)))
        when_b = timezone.make_aware(datetime.combine(self.day, time(22, 0)))
        a = Event.objects.create(
            name='Sunday Night', shortcode='SUNN1',
            start_date=when_a, start_time='9:00 PM',
            orig_link='https://www.instagram.com/p/SUNN1/',
            poster=self.acct, is_event=True, is_duplicate=False,
            suppressed=False, forLocation='Bali',
            venue=Venue.objects.create(name='Il Salotto', city='Bali'))
        b = Event.objects.create(
            name='PULSE Sunday Night at Vault Bali', shortcode='PULS1',
            start_date=when_b, start_time='10:00 PM',
            orig_link='https://www.instagram.com/p/PULS1/',
            poster=self.acct, is_event=True, is_duplicate=False,
            suppressed=False, forLocation='Bali',
            venue=Venue.objects.create(name='Vault Bali', city='Bali'))
        self._run()
        self.assertEqual(EventMatch.objects.count(), 0)
        self.assertFalse(
            EventMatch.objects.filter(
                event_a__in=[a, b], event_b__in=[a, b]).exists())

    def test_boxing_day_pair_is_not_queued(self):
        # Same owner pair as the unit test, through detect_duplicates.
        # Shared holiday name plus a 30-bit flyer distance must not queue.
        when = timezone.make_aware(datetime.combine(self.day, time(21, 0)))
        a = Event.objects.create(
            name='Boxing Day Bash - Resident Rumble Back to Back',
            shortcode='DgbsWNZk2g9', start_date=when,
            artist='Resident Rumble', image_dhash='0d8e96cc9e273326',
            orig_link='https://www.instagram.com/p/DgbsWNZk2g9/',
            poster=self.acct, is_event=True, is_duplicate=False,
            suppressed=False, forLocation='Bali',
            venue=Venue.objects.create(
                name='Red Ruby',
                address='Jl. Petitenget No. 919 Seminyak, Bali, Indonesia',
                city='Bali'))
        b = Event.objects.create(
            name='ELATION 4th Anniversary Boxing Day Edition',
            shortcode='Dgy0vksPwnW', start_date=when,
            artist='Elation', image_dhash='cdcd319487a448c3',
            orig_link='https://www.instagram.com/p/Dgy0vksPwnW/',
            poster=self.acct, is_event=True, is_duplicate=False,
            suppressed=False, forLocation='Bali',
            venue=Venue.objects.create(name='Desa Kitsune', city='Bali'))
        self._run()
        self.assertEqual(EventMatch.objects.count(), 0)
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)

    def test_partial_title_plus_similar_flyer_queues_without_merge(self):
        base = '0123456789abcdef'
        a = self._ev(
            'Sunday Night Session', 'MIX1', venue='Il Salotto',
            image_dhash=base)
        b = self._ev(
            'PULSE Sunday Session', 'MIX2', venue='Vault Bali',
            address='Vault 9', image_dhash=_flip_bits(base, 14))
        self._run()
        self.assertTrue(
            EventMatch.objects.filter(
                event_a__in=[a, b], event_b__in=[a, b],
                status='pending').exists())
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)

    def test_partial_title_plus_same_venue_queues_without_merge(self):
        a = self._ev('Open Mic', 'MIC1', venue='The Room')
        b = self._ev('Open Mic Mondays Late Show Special', 'MIC2',
                     venue='The Room')
        self._run()
        self.assertTrue(
            EventMatch.objects.filter(
                event_a__in=[a, b], event_b__in=[a, b],
                status='pending').exists())
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)

    def test_bingewatch_sound_nightclub_four_cards_are_caught(self):
        # Owner 2026-12-18: four LA listings for one Sound Nightclub night
        # (100039 / 104851 / 104852 / 103407). Titles differ (Party /
        # Celebration / Open to Close), one flyer missing, one untitled
        # IG-handle artist (Bingewatchmusic). Same room + shared act must
        # catch them; venue+clock alone must not (see precision guards).
        acct = Account.objects.create(
            user='blindtiger.la', forLocation='Los Angeles')
        when = timezone.make_aware(datetime.combine(self.day, time(22, 0)))
        v_addr = Venue.objects.create(
            name='Sound Nightclub',
            address='1642 N. Las Palmas Ave, Los Angeles, CA 90028',
            city='Los Angeles')
        v_holly = Venue.objects.create(
            name='Sound Nightclub', address='', city='Hollywood')
        v_plain = Venue.objects.create(
            name='Sound Nightclub', address='', city='Los Angeles')
        party = Event.objects.create(
            name='Bingewatch Birthday Party',
            artist='Bingewatch, Special Guests from Blind Tiger Fam',
            shortcode='DgLdWD4ksvI', start_date=when, start_time='10:00 PM',
            image_dhash='8e0f0f8f1703331b', host='Blind Tiger',
            promoter='Blind Tiger',
            orig_link='https://www.instagram.com/p/DgLdWD4ksvI/',
            poster=acct, is_event=True, is_duplicate=False, suppressed=False,
            forLocation='Los Angeles', venue=v_addr)
        celebration = Event.objects.create(
            name='Bingewatch Birthday Celebration',
            artist='Blind Tiger, Bingewatch',
            shortcode='Dg9CmNtG_Tf', start_date=when, start_time='10:00 PM',
            image_dhash=None, host='Blind Tiger', promoter='Blind Tiger',
            orig_link='https://www.instagram.com/p/Dg9CmNtG_Tf/',
            poster=acct, is_event=True, is_duplicate=False, suppressed=False,
            forLocation='Los Angeles', venue=v_holly)
        open_close = Event.objects.create(
            name='Bingewatch Open to Close Birthday',
            artist='Bingewatch',
            shortcode='Dg9CmNtG_TfB', start_date=when, start_time='10:00 PM',
            image_dhash='4130584e0e1a722a', host='Blind Tiger',
            promoter='Blind Tiger',
            orig_link='https://www.instagram.com/p/Dg9CmNtG_Tf/',
            poster=acct, is_event=True, is_duplicate=False, suppressed=False,
            forLocation='Los Angeles', venue=v_holly)
        handle = Event.objects.create(
            name=None, artist='Bingewatchmusic',
            shortcode='DgqiMnyp0YT', start_date=when, start_time=None,
            image_dhash='9303ffff73629020',
            orig_link='https://www.instagram.com/p/DgqiMnyp0YT/',
            poster=acct, is_event=True, is_duplicate=False, suppressed=False,
            forLocation='Los Angeles', venue=v_plain)
        ids = [party.id, celebration.id, open_close.id, handle.id]
        self._run()
        # Titled same-room same-clock pairs may auto-merge; the untitled
        # handle card at least queues against a survivor. Not all four
        # may stay as separate pending rows.
        visible = Event.objects.filter(
            id__in=ids, suppressed=False, is_duplicate=False)
        self.assertLessEqual(visible.count(), 2)
        self.assertTrue(
            visible.count() == 1
            or EventMatch.objects.filter(
                status='pending',
                event_a_id__in=ids, event_b_id__in=ids).exists())
        # Untitled handle must not be the lone survivor while titled
        # twins stay public unflagged.
        if visible.count() > 1:
            self.assertTrue(
                EventMatch.objects.filter(
                    status='pending',
                    event_a_id__in=ids, event_b_id__in=ids).exists())
