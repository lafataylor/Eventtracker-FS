"""Fill missing local-script Suggest aliases (LAF-157).

Expand from trusted Latin labels into missing scripts for the metro's
primary language(s). Deterministic kana only — no invented kanji, no MT.
"""
from unittest.mock import MagicMock, patch

import jwt
from django.test import TestCase

from c_admin.script_forms import (
    country_code_for_pin,
    expand_missing_script_forms,
    romaji_to_kana_forms,
    script_fill_language_codes,
)
from c_auth.models import User


class ScriptFormsUnitTests(TestCase):
    def test_tokyo_pin_requests_japanese_script_fill(self):
        self.assertEqual(country_code_for_pin(35.68, 139.76), 'JP')
        self.assertEqual(
            script_fill_language_codes(35.68, 139.76, 'Tokyo'),
            ['ja'],
        )

    def test_seoul_pin_requests_korean_script_fill(self):
        self.assertEqual(country_code_for_pin(37.57, 126.98), 'KR')
        self.assertEqual(
            script_fill_language_codes(37.57, 126.98, 'Seoul'),
            ['ko'],
        )

    def test_berlin_pin_needs_no_script_fill(self):
        # German is Latin — expanding scripts would invent nothing useful.
        self.assertEqual(country_code_for_pin(52.52, 13.40), 'DE')
        self.assertEqual(
            script_fill_language_codes(52.52, 13.40, 'Berlin'),
            [],
        )

    def test_cdmx_and_bali_need_no_script_fill(self):
        self.assertEqual(
            script_fill_language_codes(19.43, -99.13, 'Mexico City'),
            [],
        )
        self.assertEqual(
            script_fill_language_codes(-8.34, 115.09, 'Bali'),
            [],
        )

    def test_romaji_to_kana_common_wards(self):
        hira, kata = romaji_to_kana_forms('Shibuya')
        self.assertEqual(hira, 'しぶや')
        self.assertEqual(kata, 'シブヤ')
        hira, kata = romaji_to_kana_forms('Shimokitazawa')
        self.assertEqual(hira, 'しもきたざわ')
        self.assertEqual(kata, 'シモキタザワ')
        hira, kata = romaji_to_kana_forms('Harajuku')
        self.assertEqual(hira, 'はらじゅく')
        self.assertEqual(kata, 'ハラジュク')

    def test_romaji_strips_ku_and_city_suffixes(self):
        hira, kata = romaji_to_kana_forms('Shibuya-ku')
        self.assertEqual(hira, 'しぶや')
        self.assertEqual(kata, 'シブヤ')
        hira, kata = romaji_to_kana_forms('Shibuya City')
        self.assertEqual(hira, 'しぶや')
        self.assertEqual(kata, 'シブヤ')

    def test_romaji_rejects_non_place_junk(self):
        self.assertIsNone(romaji_to_kana_forms(''))
        self.assertIsNone(romaji_to_kana_forms('渋谷'))
        self.assertIsNone(romaji_to_kana_forms('P-0042'))
        self.assertIsNone(romaji_to_kana_forms('123'))
        # Incomplete / mixed Latin leftovers must not invent half-kana.
        self.assertIsNone(romaji_to_kana_forms('xxqzz'))

    def test_expand_adds_kana_when_ja_and_missing(self):
        out = expand_missing_script_forms(
            ['Shibuya', 'Harajuku', '渋谷'],
            languages=['ja'],
        )
        self.assertEqual(out[0], 'Shibuya')
        self.assertIn('シブヤ', out)
        self.assertIn('しぶや', out)
        self.assertIn('ハラジュク', out)
        self.assertIn('はらじゅく', out)
        # Already-present kanji stays; we never invent new kanji.
        self.assertEqual(out.count('渋谷'), 1)
        kanji_labels = [
            label for label in out
            if any('\u4e00' <= ch <= '\u9fff' for ch in label)
        ]
        self.assertEqual(kanji_labels, ['渋谷'])

    def test_expand_dedupes_casefold_and_existing_kana(self):
        out = expand_missing_script_forms(
            ['Shibuya', 'シブヤ', 'shibuya'],
            languages=['ja'],
        )
        keys = [x.casefold() for x in out]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(out.count('シブヤ'), 1)
        self.assertIn('しぶや', out)

    def test_expand_noop_without_script_languages(self):
        labels = ['Kreuzberg', 'Neukölln', 'Shibuya']
        self.assertEqual(
            expand_missing_script_forms(labels, languages=[]),
            labels,
        )
        self.assertEqual(
            expand_missing_script_forms(labels, languages=['de']),
            labels,
        )

    def test_expand_preserves_latin_matching_labels(self):
        out = expand_missing_script_forms(
            ['Shimokitazawa', 'Ebisu'],
            languages=['ja'],
        )
        self.assertIn('Shimokitazawa', out)
        self.assertIn('Ebisu', out)


class ScriptFormsSuggestApiTests(TestCase):
    def setUp(self):
        u = User.objects.create(email='script@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')

    def _auth(self):
        return {'HTTP_AUTHORIZATION': 'Token ' + self.tok}

    @patch('c_admin.views.suggest_osm_aliases')
    @patch('c_admin.views.suggest_neighborhood_aliases')
    def test_tokyo_suggest_fills_kana_from_latin(
            self, mock_places, mock_osm):
        mock_places.return_value = ['Shibuya', 'Harajuku']
        mock_osm.return_value = ['Shimokitazawa']
        res = self.client.get(
            '/v1/admin/cities/suggest/',
            {
                'name': 'Tokyo',
                'lat': '35.68',
                'lng': '139.76',
                'radius_miles': '50',
            },
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        suggestions = res.json()['places_suggestions']
        self.assertIn('Shibuya', suggestions)
        self.assertIn('Harajuku', suggestions)
        self.assertIn('Shimokitazawa', suggestions)
        self.assertIn('シブヤ', suggestions)
        self.assertIn('しぶや', suggestions)
        self.assertIn('ハラジュク', suggestions)
        self.assertIn('シモキタザワ', suggestions)

    @patch('c_admin.views.suggest_osm_aliases')
    @patch('c_admin.views.suggest_neighborhood_aliases')
    def test_berlin_suggest_does_not_invent_kana(
            self, mock_places, mock_osm):
        mock_places.return_value = ['Kreuzberg', 'Neukölln']
        mock_osm.return_value = []
        res = self.client.get(
            '/v1/admin/cities/suggest/',
            {'name': 'Berlin', 'lat': '52.52', 'lng': '13.40'},
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            res.json()['places_suggestions'],
            ['Kreuzberg', 'Neukölln'],
        )

    @patch('c_admin.views.suggest_osm_aliases')
    @patch('c_admin.views.suggest_neighborhood_aliases')
    def test_local_language_places_pass_for_tokyo(
            self, mock_places, mock_osm):
        # Default pass returns English; local-language pass returns kanji.
        def fake_places(city_name, **kwargs):
            if kwargs.get('language_code') == 'ja':
                return ['渋谷', '原宿']
            return ['Shibuya', 'Harajuku']

        mock_places.side_effect = fake_places
        mock_osm.return_value = []
        res = self.client.get(
            '/v1/admin/cities/suggest/',
            {'name': 'Tokyo', 'lat': '35.68', 'lng': '139.76'},
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        suggestions = res.json()['places_suggestions']
        self.assertIn('Shibuya', suggestions)
        self.assertIn('渋谷', suggestions)
        self.assertIn('原宿', suggestions)
        codes = [
            call.kwargs.get('language_code')
            for call in mock_places.call_args_list
        ]
        self.assertIn(None, codes)
        self.assertIn('ja', codes)

    @patch('c_admin.views.suggest_osm_aliases')
    @patch('c_admin.views.suggest_neighborhood_aliases')
    def test_sources_count_default_places_only(
            self, mock_places, mock_osm):
        # suggestion_sources.places stays the default (English) pass count;
        # local-language fills merge into places_suggestions without
        # double-counting the Places source tally.
        mock_places.return_value = ['Shibuya']
        mock_osm.return_value = ['Shibuya-ku']
        res = self.client.get(
            '/v1/admin/cities/suggest/',
            {'name': 'Tokyo', 'lat': '35.68', 'lng': '139.76'},
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body['suggestion_sources']['places'], 1)
        self.assertEqual(body['suggestion_sources']['osm'], 1)
        self.assertIn('local_scripts', body['suggestion_sources'])
