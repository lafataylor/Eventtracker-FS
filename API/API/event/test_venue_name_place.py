"""Venue-name place compare: ignore punctuation, about 85% similar.

Owner 2026-12-20. The Grove 5K pair (events 104878 / 105504) stored
venue names `new balance flagship, the grove` and `New Balance Flagship`.
rapidfuzz token_set_ratio does not treat a comma as a token break, so
that pair scored 78.4 and missed the old 90 same-place bar. Dropping
the comma makes the same compare 100.

Standing rule: strip punctuation before the same_place name compare,
and count names about 85% similar as one place. Venue still only
supports a duplicate; it does not merge on its own. Flyer and title
thresholds stay where they are.
"""
from datetime import date

from django.test import TestCase

from event.dedupe import (
    DHASH_AUTO_MERGE_BITS,
    WIDE_NEAR_TITLE_RATIO,
    WIDE_PLACE_NAME_SIM,
    WIDE_TITLE_SIM,
    candidate_pair_score,
    same_place,
    wide_net_reason,
)
from event.ingest import normalize_text


def _place_sig(**kw):
    base = dict(
        id=1, name='', artist='', venue='', venue_name='',
        date=date(2026, 12, 19), local_date=date(2026, 12, 19),
        poster=7, start_time='', image_dhash=None,
        city_metros=frozenset({'Los Angeles'}), is_event=True,
    )
    base.update(kw)
    if base['venue_name'] and not base['venue']:
        base['venue'] = base['venue_name']
    return base


class VenueNamePlaceTests(TestCase):
    def test_grove_flagship_names_count_as_the_same_place(self):
        # 104878 / 105504. Comma in "flagship, the grove" used to glue
        # the token and score 78.4, under the old 90 bar.
        a = _place_sig(
            id=104878,
            venue_name=normalize_text('new balance flagship, the grove'),
        )
        b = _place_sig(
            id=105504,
            venue_name=normalize_text('New Balance Flagship'),
            poster=8,
        )
        self.assertTrue(same_place(a, b))

    def test_punctuation_in_venue_names_is_ignored(self):
        # Hyphen currently glues "gold-diggers" into one token (score 58).
        a = _place_sig(venue_name=normalize_text('Gold-Diggers'))
        b = _place_sig(venue_name=normalize_text('Gold Diggers'), poster=8)
        self.assertTrue(same_place(a, b))

    def test_venue_names_about_85_percent_similar_are_the_same_place(self):
        # Teragram / Telegram ballroom is 88.2 after article strip: under
        # the old 90 bar, inside the owner's about-85 leniency.
        a = _place_sig(venue_name=normalize_text('Teragram Ballroom'))
        b = _place_sig(venue_name=normalize_text('Telegram Ballroom'), poster=8)
        self.assertTrue(same_place(a, b))

    def test_same_place_name_bar_is_85(self):
        self.assertEqual(WIDE_PLACE_NAME_SIM, 85.0)

    def test_echoplex_and_echo_stay_distinct_places(self):
        # After article strip this pair is ~67, still under 85.
        a = _place_sig(venue_name=normalize_text('The Echoplex'))
        b = _place_sig(venue_name=normalize_text('The Echo'), poster=8)
        self.assertFalse(same_place(a, b))

    def test_venue_similarity_alone_does_not_queue_or_merge(self):
        # Precision over recall: same room, unrelated titles, no flyer
        # or lineup. Place is supporting only.
        a = _place_sig(
            id=104878,
            name=normalize_text('Kids of Immigrants'),
            venue_name=normalize_text('new balance flagship, the grove'),
        )
        b = _place_sig(
            id=105504,
            name=normalize_text('Small Business Saturday'),
            venue_name=normalize_text('New Balance Flagship'),
            poster=8,
        )
        self.assertTrue(same_place(a, b))
        self.assertIsNone(wide_net_reason(a, b))
        self.assertIsNone(candidate_pair_score(a, b))

    def test_flyer_and_title_thresholds_stay_put(self):
        self.assertEqual(DHASH_AUTO_MERGE_BITS, 1)
        self.assertEqual(WIDE_TITLE_SIM, 70.0)
        self.assertEqual(WIDE_NEAR_TITLE_RATIO, 85.0)
