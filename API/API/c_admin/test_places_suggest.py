"""Places API (New) neighborhood suggestions — mocked HTTP (LAF-141)."""
from unittest.mock import MagicMock, patch

import jwt
from django.test import TestCase, override_settings

from c_admin.places_suggest import (
    PLACES_AUTOCOMPLETE_URL,
    PLACES_TEXT_SEARCH_URL,
    suggest_neighborhood_aliases,
)
from c_auth.models import User


class PlacesSuggestUnitTests(TestCase):
    def test_merges_text_search_and_autocomplete_names(self):
        session = MagicMock()

        def fake_post(url, headers=None, json=None, timeout=None):
            response = MagicMock()
            response.status_code = 200
            if url == PLACES_TEXT_SEARCH_URL:
                response.json.return_value = {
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
                }
            else:
                self.assertEqual(url, PLACES_AUTOCOMPLETE_URL)
                response.json.return_value = {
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
                }
            response.raise_for_status = MagicMock()
            return response

        session.post.side_effect = fake_post
        names = suggest_neighborhood_aliases(
            'Bogotá',
            lat=4.71,
            lng=-74.07,
            api_key='test-key-not-real',
            session=session,
        )
        self.assertEqual(names, ['Chapinero', 'Zona T'])
        self.assertEqual(session.post.call_count, 2)
        # Key reaches Google only via header — assert shape, not value dump.
        first_headers = session.post.call_args_list[0].kwargs['headers']
        self.assertIn('X-Goog-Api-Key', first_headers)
        self.assertEqual(first_headers['X-Goog-Api-Key'], 'test-key-not-real')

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

    @patch('c_admin.views.suggest_neighborhood_aliases')
    def test_suggest_endpoint_returns_places_suggestions(self, mock_suggest):
        mock_suggest.return_value = ['Kreuzberg', 'Neukölln']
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
        kwargs = mock_suggest.call_args.kwargs
        self.assertAlmostEqual(kwargs['lat'], 52.52)
        self.assertAlmostEqual(kwargs['lng'], 13.40)

    def test_suggest_requires_name(self):
        res = self.client.get('/v1/admin/cities/suggest/', **self._auth())
        self.assertEqual(res.status_code, 400)
