"""Places API (New) neighborhood suggestions — mocked HTTP (LAF-141)."""
import re
from unittest.mock import MagicMock, patch

import jwt
from django.test import TestCase

from c_admin.places_suggest import (
    PLACES_AUTOCOMPLETE_URL,
    PLACES_TEXT_SEARCH_URL,
    _AUTOCOMPLETE_AREA_TYPES,
    _AUTOCOMPLETE_INPUT_TEMPLATES,
    _AUTOCOMPLETE_PREFIX_CHARS,
    _AUTOCOMPLETE_REGION_TYPES,
    _TEXT_QUERY_TEMPLATES,
    suggest_neighborhood_aliases,
)
from c_auth.models import User


def _ok_response(payload):
    response = MagicMock()
    response.status_code = 200
    response.json.return_value = payload
    response.raise_for_status = MagicMock()
    return response


class PlacesSuggestUnitTests(TestCase):
    def test_merges_text_search_and_autocomplete_names(self):
        session = MagicMock()
        text_calls = []
        auto_calls = []

        def fake_post(url, headers=None, json=None, timeout=None):
            if url == PLACES_TEXT_SEARCH_URL:
                text_calls.append(json)
                query = (json or {}).get('textQuery') or ''
                if query.startswith('neighborhoods in'):
                    return _ok_response({
                        'places': [
                            {
                                'displayName': {'text': 'Chapinero'},
                                'types': ['neighborhood', 'political'],
                            },
                            {
                                'displayName': {'text': 'Some Cafe'},
                                'types': ['cafe', 'establishment'],
                            },
                            {
                                'displayName': {'text': 'Bogotá'},
                                'types': ['locality', 'political'],
                            },
                        ]
                    })
                if query.startswith('districts in'):
                    return _ok_response({
                        'places': [
                            {
                                'displayName': {'text': 'La Candelaria'},
                                'types': ['neighborhood', 'political'],
                            },
                        ]
                    })
                return _ok_response({'places': []})
            self.assertEqual(url, PLACES_AUTOCOMPLETE_URL)
            auto_calls.append(json)
            inp = (json or {}).get('input') or ''
            if inp == 'Bogotá':
                return _ok_response({
                    'suggestions': [
                        {
                            'placePrediction': {
                                'text': {'text': 'Zona T, Bogotá, Colombia'},
                                'structuredFormat': {
                                    'mainText': {'text': 'Zona T'},
                                },
                                'types': ['neighborhood'],
                            }
                        },
                        {
                            'placePrediction': {
                                'text': {'text': 'Chapinero, Bogotá'},
                                'structuredFormat': {
                                    'mainText': {'text': 'Chapinero'},
                                },
                                'types': ['sublocality'],
                            }
                        },
                    ]
                })
            if 'districts in' in inp:
                return _ok_response({
                    'suggestions': [
                        {
                            'placePrediction': {
                                'text': {'text': 'Teusaquillo, Bogotá'},
                                'structuredFormat': {
                                    'mainText': {'text': 'Teusaquillo'},
                                },
                                'types': ['sublocality_level_1', 'political'],
                            }
                        },
                    ]
                })
            return _ok_response({'suggestions': []})

        session.post.side_effect = fake_post
        names = suggest_neighborhood_aliases(
            'Bogotá',
            lat=4.71,
            lng=-74.07,
            radius_m=25000,
            api_key='test-key-not-real',
            session=session,
        )
        self.assertEqual(
            names,
            ['Chapinero', 'La Candelaria', 'Zona T', 'Teusaquillo'],
        )
        # One Text Search per wording template (no nextPageToken → no paging).
        self.assertEqual(len(text_calls), len(_TEXT_QUERY_TEMPLATES))
        self.assertEqual(
            [c['textQuery'] for c in text_calls],
            [t % 'Bogotá' for t in _TEXT_QUERY_TEMPLATES],
        )
        # Phrased inputs × (regions + area types) + letter-prefix area types.
        expected_auto = (
            len(_AUTOCOMPLETE_INPUT_TEMPLATES) * 2
            + len(_AUTOCOMPLETE_PREFIX_CHARS)
        )
        self.assertEqual(len(auto_calls), expected_auto)
        self.assertEqual(
            auto_calls[0]['includedPrimaryTypes'],
            list(_AUTOCOMPLETE_REGION_TYPES),
        )
        self.assertEqual(
            auto_calls[1]['includedPrimaryTypes'],
            list(_AUTOCOMPLETE_AREA_TYPES),
        )
        # Coverage radius replaces the hard 40 km Places bias.
        self.assertEqual(
            text_calls[0]['locationBias']['circle']['radius'],
            25000.0,
        )
        self.assertEqual(
            auto_calls[0]['locationBias']['circle']['radius'],
            25000.0,
        )
        # Key reaches Google only via header — assert shape, not value dump.
        first_headers = session.post.call_args_list[0].kwargs['headers']
        self.assertIn('X-Goog-Api-Key', first_headers)
        self.assertEqual(first_headers['X-Goog-Api-Key'], 'test-key-not-real')
        self.assertIn('nextPageToken', first_headers['X-Goog-FieldMask'])

    def test_text_search_follows_next_page_token(self):
        session = MagicMock()
        text_bodies = []

        def fake_post(url, headers=None, json=None, timeout=None):
            if url == PLACES_TEXT_SEARCH_URL:
                text_bodies.append(dict(json or {}))
                query = (json or {}).get('textQuery') or ''
                token = (json or {}).get('pageToken')
                if query.startswith('neighborhoods in') and not token:
                    return _ok_response({
                        'places': [
                            {
                                'displayName': {'text': 'PageOne Hood'},
                                'types': ['neighborhood'],
                            },
                        ],
                        'nextPageToken': 'tok-page-2',
                    })
                if query.startswith('neighborhoods in') and token == 'tok-page-2':
                    return _ok_response({
                        'places': [
                            {
                                'displayName': {'text': 'PageTwo Hood'},
                                'types': ['sublocality'],
                            },
                        ],
                    })
                return _ok_response({'places': []})
            return _ok_response({'suggestions': []})

        session.post.side_effect = fake_post
        names = suggest_neighborhood_aliases(
            'Berlin',
            lat=52.52,
            lng=13.40,
            api_key='test-key-not-real',
            session=session,
        )
        self.assertIn('PageOne Hood', names)
        self.assertIn('PageTwo Hood', names)
        neighborhood_bodies = [
            b for b in text_bodies
            if (b.get('textQuery') or '').startswith('neighborhoods in')
        ]
        self.assertEqual(len(neighborhood_bodies), 2)
        self.assertNotIn('pageToken', neighborhood_bodies[0])
        self.assertEqual(neighborhood_bodies[1].get('pageToken'), 'tok-page-2')

    def test_multi_query_yield_reaches_dozens(self):
        """Capacity check: multi-query + paging + autocomplete can yield dozens."""
        session = MagicMock()

        def fake_post(url, headers=None, json=None, timeout=None):
            if url == PLACES_TEXT_SEARCH_URL:
                query = (json or {}).get('textQuery') or ''
                token = (json or {}).get('pageToken')
                # Tag each wording so names stay unique across templates.
                prefix = query.split(' in ', 1)[0].replace(' ', '_')
                if not token:
                    places = [
                        {
                            'displayName': {
                                'text': '%s_n%02d' % (prefix, i),
                            },
                            'types': ['neighborhood', 'political'],
                        }
                        for i in range(20)
                    ]
                    return _ok_response({
                        'places': places,
                        'nextPageToken': 'page-2-%s' % prefix,
                    })
                if token.startswith('page-2-'):
                    places = [
                        {
                            'displayName': {
                                'text': '%s_n%02d' % (prefix, i),
                            },
                            'types': ['sublocality', 'political'],
                        }
                        for i in range(20, 40)
                    ]
                    return _ok_response({
                        'places': places,
                        'nextPageToken': 'page-3-%s' % prefix,
                    })
                places = [
                    {
                        'displayName': {
                            'text': '%s_n%02d' % (prefix, i),
                        },
                        'types': ['colloquial_area'],
                    }
                    for i in range(40, 60)
                ]
                return _ok_response({'places': places})
            # Autocomplete: five unique names per input template.
            inp = (json or {}).get('input') or ''
            slug = re.sub(r'[^a-z0-9]+', '_', inp.casefold()).strip('_')
            suggestions = [
                {
                    'placePrediction': {
                        'text': {'text': 'auto_%s_%d, City' % (slug, i)},
                        'structuredFormat': {
                            'mainText': {
                                'text': 'auto_%s_%d' % (slug, i),
                            },
                        },
                        'types': ['neighborhood'],
                    }
                }
                for i in range(5)
            ]
            return _ok_response({'suggestions': suggestions})

        session.post.side_effect = fake_post
        names = suggest_neighborhood_aliases(
            'Lisbon',
            lat=38.72,
            lng=-9.14,
            api_key='test-key-not-real',
            session=session,
        )
        # Multi-query text paging + autocomplete → soft cap (~150), not zero.
        from c_admin.places_suggest import _SOFT_YIELD_CAP
        self.assertGreaterEqual(len(names), _SOFT_YIELD_CAP)
        self.assertEqual(len(names), len(set(n.casefold() for n in names)))
        # Soft cap must stop further Places calls (wall-clock / FE timeout).
        self.assertLess(
            session.post.call_count,
            len(_TEXT_QUERY_TEMPLATES) * 3
            + len(_AUTOCOMPLETE_INPUT_TEMPLATES) * 2
            + len(_AUTOCOMPLETE_PREFIX_CHARS),
        )

    def test_soft_fail_keeps_partial_places_chips(self):
        """One Autocomplete 500 must not wipe earlier Text Search names."""
        import requests as req

        session = MagicMock()
        auto_seen = {'n': 0}

        def fake_post(url, headers=None, json=None, timeout=None):
            if url == PLACES_TEXT_SEARCH_URL:
                query = (json or {}).get('textQuery') or ''
                if query.startswith('neighborhoods in'):
                    return _ok_response({
                        'places': [
                            {
                                'displayName': {'text': 'Shimokitazawa'},
                                'types': ['neighborhood', 'political'],
                            },
                        ]
                    })
                return _ok_response({'places': []})
            auto_seen['n'] += 1
            if auto_seen['n'] == 1:
                bad = MagicMock()
                bad.status_code = 500
                bad.text = 'boom'
                bad.raise_for_status.side_effect = req.HTTPError('500')
                return bad
            return _ok_response({
                'suggestions': [
                    {
                        'placePrediction': {
                            'text': {'text': 'Harajuku, Tokyo'},
                            'structuredFormat': {
                                'mainText': {'text': 'Harajuku'},
                            },
                            'types': ['neighborhood'],
                        }
                    },
                ]
            })

        session.post.side_effect = fake_post
        names = suggest_neighborhood_aliases(
            'Tokyo',
            lat=35.68,
            lng=139.76,
            api_key='test-key-not-real',
            session=session,
        )
        self.assertIn('Shimokitazawa', names)
        self.assertIn('Harajuku', names)

    def test_all_places_failures_raise_when_empty(self):
        import requests as req

        session = MagicMock()

        def fake_post(url, headers=None, json=None, timeout=None):
            bad = MagicMock()
            bad.status_code = 503
            bad.text = 'down'
            bad.raise_for_status.side_effect = req.HTTPError('503')
            return bad

        session.post.side_effect = fake_post
        with self.assertRaises(req.HTTPError):
            suggest_neighborhood_aliases(
                'Tokyo',
                lat=35.68,
                lng=139.76,
                api_key='test-key-not-real',
                session=session,
            )

    def test_missing_key_returns_empty_without_http(self):
        session = MagicMock()
        with patch.dict('os.environ', {'GOOGLE_MAPS_API_KEY': ''}, clear=False):
            names = suggest_neighborhood_aliases(
                'Lisbon',
                api_key='',
                session=session,
            )
        self.assertEqual(names, [])
        session.post.assert_not_called()


class PlacesSuggestApiTests(TestCase):
    def setUp(self):
        u = User.objects.create(email='places@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')

    def _auth(self):
        return {'HTTP_AUTHORIZATION': 'Token ' + self.tok}

    @patch('c_admin.views.suggest_osm_aliases')
    @patch('c_admin.views.suggest_neighborhood_aliases')
    def test_suggest_endpoint_returns_places_suggestions(
            self, mock_suggest, mock_osm):
        mock_suggest.return_value = ['Kreuzberg', 'Neukölln']
        mock_osm.return_value = []
        res = self.client.get(
            '/v1/admin/cities/suggest/',
            {'name': 'Berlin', 'lat': '52.52', 'lng': '13.40'},
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body['name'], 'Berlin')
        self.assertEqual(body['places_suggestions'], ['Kreuzberg', 'Neukölln'])
        mock_suggest.assert_called_once()
        mock_osm.assert_called_once()
        kwargs = mock_suggest.call_args.kwargs
        self.assertAlmostEqual(kwargs['lat'], 52.52)
        self.assertAlmostEqual(kwargs['lng'], 13.40)
        self.assertAlmostEqual(kwargs['radius_m'], 40000.0)

    def test_suggest_requires_name(self):
        res = self.client.get('/v1/admin/cities/suggest/', **self._auth())
        self.assertEqual(res.status_code, 400)

    @patch('c_admin.views.suggest_osm_aliases')
    @patch('c_admin.views.suggest_neighborhood_aliases')
    def test_suggest_osm_only_when_places_raises(
            self, mock_places, mock_osm):
        """Places hard-fail must not block OSM chips (Tokyo / LAF-151)."""
        import requests as req
        mock_places.side_effect = req.HTTPError('Places down')
        mock_osm.return_value = ['Shibuya-ku', 'Harajuku']
        res = self.client.get(
            '/v1/admin/cities/suggest/',
            {
                'name': 'Tokyo',
                'lat': '35.68',
                'lng': '139.76',
                'radius_miles': '20',
            },
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(
            body['places_suggestions'],
            ['Shibuya-ku', 'Harajuku'],
        )
        self.assertEqual(
            body['suggestion_sources'],
            {'places': 0, 'osm': 2},
        )

    @patch('c_admin.views.suggest_osm_aliases')
    @patch('c_admin.views.suggest_neighborhood_aliases')
    def test_suggest_unavailable_only_when_both_fail(
            self, mock_places, mock_osm):
        import requests as req
        mock_places.side_effect = req.HTTPError('Places down')
        mock_osm.side_effect = req.HTTPError('Overpass down')
        res = self.client.get(
            '/v1/admin/cities/suggest/',
            {'name': 'Tokyo', 'lat': '35.68', 'lng': '139.76'},
            **self._auth(),
        )
        self.assertEqual(res.status_code, 403)
        self.assertIn(
            'unavailable',
            (res.json().get('message') or '').lower(),
        )
