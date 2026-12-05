"""OSM Overpass gazetteer suggestions — mocked HTTP (Phase 3+)."""
from unittest.mock import MagicMock, patch

import jwt
from django.test import TestCase

from c_admin.gazetteer_suggest import (
    OVERPASS_URL,
    merge_alias_suggestion_lists,
    resolve_coverage_radius_m,
    suggest_osm_aliases,
)
from c_auth.models import User


def _ok_response(payload):
    response = MagicMock()
    response.status_code = 200
    response.headers = {'Content-Type': 'application/json'}
    response.json.return_value = payload
    response.text = '{}'
    response.raise_for_status = MagicMock()
    return response


class GazetteerUnitTests(TestCase):
    def test_overpass_names_inside_radius(self):
        session = MagicMock()
        session.post.return_value = _ok_response({
            'elements': [
                {
                    'type': 'node',
                    'tags': {
                        'place': 'suburb',
                        'name': 'Shibuya',
                        'name:en': 'Shibuya',
                    },
                },
                {
                    'type': 'node',
                    'tags': {
                        'place': 'neighbourhood',
                        'name': 'Harajuku',
                    },
                },
                {
                    'type': 'node',
                    'tags': {
                        'place': 'suburb',
                        'name': 'Tokyo',
                    },
                },
                {
                    'type': 'relation',
                    'tags': {
                        'boundary': 'administrative',
                        'admin_level': '7',
                        'place': 'suburb',
                        'name:en': 'Shimokitazawa',
                        'name': '下北沢',
                    },
                },
            ]
        })
        names = suggest_osm_aliases(
            'Tokyo',
            lat=35.68,
            lng=139.76,
            radius_m=50000,
            session=session,
            overpass_urls=[OVERPASS_URL],
        )
        # City name itself dropped; both EN + JA kept; ward-like variants.
        self.assertIn('Shibuya', names)
        self.assertIn('Shibuya-ku', names)
        self.assertIn('Shibuya City', names)
        self.assertIn('Harajuku', names)
        self.assertIn('Shimokitazawa', names)
        self.assertIn('下北沢', names)
        self.assertNotIn('Tokyo', names)
        session.post.assert_called_once()
        kwargs = session.post.call_args.kwargs
        self.assertEqual(session.post.call_args.args[0], OVERPASS_URL)
        ql = kwargs['data']['data']
        self.assertIn('around:50000,35.68,139.76', ql)
        self.assertIn('boundary', ql)
        self.assertIn('admin_level', ql)
        self.assertIn('User-Agent', kwargs['headers'])

    def test_large_osm_dump_not_truncated(self):
        """Tokyo-scale Overpass dumps keep 100–200+ (and more) for Accept UI.

        2026-12-04: owner OK with large alias lists; NewCityDialog already
        scrolls. Do not truncate OSM yield for storage/UI reasons.
        """
        session = MagicMock()
        elements = [
            {
                'type': 'node',
                'tags': {
                    'place': 'neighbourhood',
                    'name': 'Nbhd-%04d' % i,
                },
            }
            for i in range(500)
        ]
        session.post.return_value = _ok_response({'elements': elements})
        names = suggest_osm_aliases(
            'Tokyo',
            lat=35.68,
            lng=139.76,
            radius_m=50000,
            session=session,
            overpass_urls=[OVERPASS_URL],
        )
        for i in range(500):
            self.assertIn('Nbhd-%04d' % i, names)
        self.assertGreaterEqual(len(names), 500)

    def test_local_language_name_tags_surface_as_suggestions(self):
        # LAF-156: harvest every name / alt / official / short (+ language
        # subtag) on the element — not a Japan-only allowlist. Never invent
        # via translate; only tags OSM already carries.
        session = MagicMock()
        session.post.return_value = _ok_response({
            'elements': [
                {
                    'type': 'node',
                    'tags': {
                        'place': 'suburb',
                        'name': 'Shibuya',
                        'name:en': 'Shibuya',
                        'name:ja': '渋谷',
                        'name:ja-Hira': 'しぶや',
                        'name:ja-Kana': 'シブヤ',
                    },
                },
                {
                    'type': 'relation',
                    'tags': {
                        'boundary': 'administrative',
                        'admin_level': '7',
                        'place': 'suburb',
                        'name': 'Shimokitazawa',
                        'name:en': 'Shimokitazawa',
                        'name:ja': '下北沢',
                        'name:ja_kana': 'シモキタザワ',
                    },
                },
                {
                    'type': 'node',
                    'tags': {
                        'place': 'suburb',
                        'name': 'Neukölln',
                        'name:en': 'Neukoelln',
                        'name:de': 'Neukölln',
                        'alt_name:de': 'Neukoelln',
                    },
                },
            ]
        })
        names = suggest_osm_aliases(
            'Tokyo',
            lat=35.68,
            lng=139.76,
            radius_m=50000,
            session=session,
            overpass_urls=[OVERPASS_URL],
        )
        self.assertIn('Shibuya', names)
        self.assertIn('渋谷', names)
        self.assertIn('しぶや', names)
        self.assertIn('シブヤ', names)
        self.assertIn('Shimokitazawa', names)
        self.assertIn('下北沢', names)
        self.assertIn('シモキタザワ', names)
        self.assertIn('Neukölln', names)
        self.assertIn('Neukoelln', names)

    def test_missing_pin_returns_empty_without_http(self):
        session = MagicMock()
        names = suggest_osm_aliases('Tokyo', session=session)
        self.assertEqual(names, [])
        session.post.assert_not_called()

    def test_merge_places_first_then_osm(self):
        merged = merge_alias_suggestion_lists(
            ['Shibuya', 'Harajuku'],
            ['Harajuku', 'Shimokitazawa', 'shibuya'],
        )
        self.assertEqual(merged, ['Shibuya', 'Harajuku', 'Shimokitazawa'])

    def test_resolve_coverage_radius_defaults_and_clamps(self):
        # Miles in → meters out. Blank keeps historical ~40 km (= 40000 m).
        self.assertEqual(resolve_coverage_radius_m(None), 40000.0)
        self.assertAlmostEqual(resolve_coverage_radius_m(25), 40233.6)
        self.assertAlmostEqual(resolve_coverage_radius_m(0.5), 1609.344)
        self.assertAlmostEqual(resolve_coverage_radius_m(500), 201168.0)

    def test_miles_km_boundary_helpers(self):
        from c_admin.gazetteer_suggest import km_to_miles, miles_to_km
        self.assertAlmostEqual(miles_to_km(50), 80.4672, places=4)
        self.assertAlmostEqual(km_to_miles(80.4672), 50.0, places=4)
        self.assertAlmostEqual(km_to_miles(miles_to_km(25)), 25.0, places=5)


class GazetteerApiTests(TestCase):
    def setUp(self):
        u = User.objects.create(email='gaz@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')

    def _auth(self):
        return {'HTTP_AUTHORIZATION': 'Token ' + self.tok}

    @patch('c_admin.views.suggest_osm_aliases')
    @patch('c_admin.views.suggest_neighborhood_aliases')
    def test_suggest_merges_places_and_osm_with_radius(
            self, mock_places, mock_osm):
        mock_places.return_value = ['Shibuya', 'Harajuku']
        mock_osm.return_value = ['Shimokitazawa', 'Harajuku']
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
        body = res.json()
        suggestions = body['places_suggestions']
        # Latin merge first; LAF-157 then appends missing kana forms.
        self.assertEqual(suggestions[0:3], ['Shibuya', 'Harajuku', 'Shimokitazawa'])
        self.assertIn('シブヤ', suggestions)
        self.assertIn('シモキタザワ', suggestions)
        self.assertEqual(body['coverage_radius_miles'], 50.0)
        self.assertEqual(body['suggestion_sources']['places'], 2)
        self.assertEqual(body['suggestion_sources']['osm'], 2)
        self.assertGreaterEqual(body['suggestion_sources']['local_scripts'], 1)
        # Default Places + local-script Places (ja) + OSM.
        self.assertGreaterEqual(mock_places.call_count, 2)
        places_kw = mock_places.call_args_list[0].kwargs
        osm_kw = mock_osm.call_args.kwargs
        self.assertAlmostEqual(places_kw['radius_m'], 80467.2)
        self.assertAlmostEqual(osm_kw['radius_m'], 80467.2)
        self.assertAlmostEqual(places_kw['lat'], 35.68)
        self.assertAlmostEqual(osm_kw['lng'], 139.76)

    @patch('c_admin.views.suggest_osm_aliases')
    @patch('c_admin.views.suggest_neighborhood_aliases')
    def test_suggest_legacy_radius_km_still_works(self, mock_places, mock_osm):
        mock_places.return_value = []
        mock_osm.return_value = []
        res = self.client.get(
            '/v1/admin/cities/suggest/',
            {
                'name': 'Tokyo',
                'lat': '35.68',
                'lng': '139.76',
                'radius_km': '50',
            },
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        # 50 km ≈ 31.069 miles → meters via miles resolver.
        self.assertAlmostEqual(
            res.json()['coverage_radius_miles'], 31.069, places=3
        )
        self.assertAlmostEqual(
            mock_places.call_args.kwargs['radius_m'], 50000.0, places=0
        )

    @patch('c_admin.views.suggest_osm_aliases')
    @patch('c_admin.views.suggest_neighborhood_aliases')
    def test_suggest_default_radius_when_omitted(self, mock_places, mock_osm):
        mock_places.return_value = []
        mock_osm.return_value = []
        res = self.client.get(
            '/v1/admin/cities/suggest/',
            {'name': 'Berlin', 'lat': '52.52', 'lng': '13.40'},
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        # Blank → 40000 m ≈ 24.855 miles (~25 in the admin UI).
        self.assertAlmostEqual(
            res.json()['coverage_radius_miles'], 24.855, places=3
        )
        self.assertAlmostEqual(
            mock_places.call_args.kwargs['radius_m'], 40000.0
        )


class SetupOnlyGuardTests(TestCase):
    """Gazetteer / Places must not be reachable from ingest paths."""

    def test_post_ingest_and_scraper_do_not_import_gazetteer(self):
        import ast
        from pathlib import Path

        base = Path(__file__).resolve().parent
        for name in ('post_ingest.py', 'scraper.py'):
            src = (base / name).read_text(encoding='utf-8')
            tree = ast.parse(src)
            imported = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imported.add(alias.name.split('.')[0])
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ''
                    imported.add(mod.split('.')[0] if mod else '')
                    for alias in node.names:
                        imported.add(alias.name)
            self.assertNotIn('gazetteer_suggest', imported, name)
            self.assertNotIn('places_suggest', imported, name)
            self.assertNotIn('suggest_osm_aliases', imported, name)
            self.assertNotIn(
                'suggest_neighborhood_aliases', imported, name
            )
            self.assertNotIn('script_forms', imported, name)
            self.assertNotIn('expand_missing_script_forms', imported, name)
            self.assertNotIn('OVERPASS', src.upper())
            self.assertNotIn('overpass-api', src.lower())
            # No per-city seed modules on the ingest path either.
            self.assertNotIn('metro_seed', imported, name)
