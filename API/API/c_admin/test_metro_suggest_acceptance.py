"""Tokyo Suggest acceptance bar — discovery via OSM fixtures, not seed lists.

Owner bar (2026-12-04): Suggest for Tokyo must surface all 23 special wards
(with X / X-ku / X City), all 26 Tokyo shi, listed neighbors, and flyer
neighborhoods (Harajuku, Shimokitazawa, …). Production code discovers these
from Overpass admin/place tags; this module only encodes the bar as fixtures
+ assertions so any metro with similar OSM tagging gets the same treatment.
"""
from unittest.mock import MagicMock, patch

import jwt
from django.test import TestCase

from c_admin.gazetteer_suggest import (
    _variant_labels,
    suggest_osm_aliases,
)
from c_auth.models import User

# --- Acceptance bar (tests only; not imported by production Suggest) ---

TOKYO_WARDS = (
    'Adachi', 'Arakawa', 'Bunkyo', 'Chiyoda', 'Chuo', 'Edogawa', 'Itabashi',
    'Katsushika', 'Kita', 'Koto', 'Meguro', 'Minato', 'Nakano', 'Nerima',
    'Ota', 'Setagaya', 'Shibuya', 'Shinagawa', 'Shinjuku', 'Suginami',
    'Sumida', 'Taito', 'Toshima',
)

TOKYO_CITIES = (
    'Akiruno', 'Akishima', 'Chofu', 'Fuchu', 'Fussa', 'Hachioji', 'Hamura',
    'Higashikurume', 'Higashimurayama', 'Higashiyamato', 'Hino', 'Inagi',
    'Kiyose', 'Kodaira', 'Koganei', 'Kokubunji', 'Komae', 'Kunitachi',
    'Machida', 'Mitaka', 'Musashimurayama', 'Musashino', 'Nishitokyo', 'Ome',
    'Tachikawa', 'Tama',
)

TOKYO_NEIGHBORS = (
    'Kawasaki', 'Yokohama', 'Saitama', 'Kawaguchi', 'Toda', 'Warabi', 'Wako',
    'Asaka', 'Niiza', 'Tokorozawa', 'Urayasu', 'Ichikawa', 'Funabashi',
    'Matsudo', 'Chiba',
)

TOKYO_NEIGHBORHOODS = (
    'Harajuku', 'Shimokitazawa', 'Kichijoji', 'Roppongi',
)

# Minimal JA stems so fixtures look like real OSM tags (discovery reads tags).
_WARD_JA = {
    'Adachi': '足立', 'Arakawa': '荒川', 'Bunkyo': '文京', 'Chiyoda': '千代田',
    'Chuo': '中央', 'Edogawa': '江戸川', 'Itabashi': '板橋',
    'Katsushika': '葛飾', 'Kita': '北', 'Koto': '江東', 'Meguro': '目黒',
    'Minato': '港', 'Nakano': '中野', 'Nerima': '練馬', 'Ota': '大田',
    'Setagaya': '世田谷', 'Shibuya': '渋谷', 'Shinagawa': '品川',
    'Shinjuku': '新宿', 'Suginami': '杉並', 'Sumida': '墨田', 'Taito': '台東',
    'Toshima': '豊島',
}


def _ok_response(payload):
    response = MagicMock()
    response.status_code = 200
    response.headers = {'Content-Type': 'application/json'}
    response.json.return_value = payload
    response.text = '{}'
    response.raise_for_status = MagicMock()
    return response


def _tokyo_overpass_fixture():
    """Simulate Overpass admin + place tags for the Tokyo acceptance bar.

    Shapes match real OSM: wards as admin relations (often place=suburb /
    name ending 区), shi / neighbors as place=city, neighborhoods as
    place=neighbourhood. Production must discover labels from these tags —
    nothing here is a Suggest seed list.
    """
    elements = []

    for en in TOKYO_WARDS:
        ja = _WARD_JA[en]
        elements.append({
            'type': 'relation',
            'tags': {
                'boundary': 'administrative',
                'admin_level': '7',
                'place': 'suburb',
                'name:en': '%s City' % en,
                'name': '%s区' % ja,
                'alt_name:en': '%s-ku' % en,
            },
        })

    for en in TOKYO_CITIES:
        elements.append({
            'type': 'node',
            'tags': {
                'place': 'city',
                'name:en': en,
                'name': en,
            },
        })

    for en in TOKYO_NEIGHBORS:
        elements.append({
            'type': 'node',
            'tags': {
                'place': 'city',
                'name:en': en,
                'name': en,
            },
        })

    for en in TOKYO_NEIGHBORHOODS:
        elements.append({
            'type': 'node',
            'tags': {
                'place': 'neighbourhood',
                'name:en': en,
                'name': en,
            },
        })

    # Chome noise must not drown the Accept UI / displace wards.
    elements.append({
        'type': 'node',
        'tags': {
            'place': 'neighbourhood',
            'name:en': 'Hanakoganei 6-chome',
            'name': '花小金井六丁目',
        },
    })

    return {'elements': elements}


class VariantExpansionUnitTests(TestCase):
    def test_ward_like_tags_emit_ku_and_city_variants(self):
        tags = {
            'boundary': 'administrative',
            'admin_level': '7',
            'place': 'suburb',
            'name:en': 'Shibuya City',
            'name': '渋谷区',
        }
        labels = _variant_labels(tags, ['Shibuya City', '渋谷区'])
        self.assertIn('Shibuya', labels)
        self.assertIn('Shibuya-ku', labels)
        self.assertIn('Shibuya City', labels)
        self.assertIn('渋谷区', labels)

    def test_city_like_tags_emit_city_variant(self):
        tags = {'place': 'city', 'name:en': 'Mitaka', 'name': '三鷹市'}
        labels = _variant_labels(tags, ['Mitaka', '三鷹市'])
        self.assertIn('Mitaka', labels)
        self.assertIn('Mitaka City', labels)
        self.assertIn('三鷹市', labels)

    def test_chome_labels_dropped(self):
        tags = {
            'place': 'neighbourhood',
            'name:en': 'Hanakoganei 6-chome',
            'name': '花小金井六丁目',
        }
        labels = _variant_labels(
            tags, ['Hanakoganei 6-chome', '花小金井六丁目']
        )
        self.assertEqual(labels, [])


class TokyoOsmDiscoveryAcceptanceTests(TestCase):
    """Fixture-backed bar: OSM discovery covers wards / shi / neighbors / hoods."""

    def test_tokyo_fixture_covers_wards_cities_neighbors_neighborhoods(self):
        session = MagicMock()
        session.post.return_value = _ok_response(_tokyo_overpass_fixture())
        names = suggest_osm_aliases(
            'Tokyo',
            lat=35.68,
            lng=139.76,
            radius_m=50000,
            session=session,
            overpass_urls=['https://example.test/interpreter'],
        )
        folded = {n.casefold() for n in names}

        self.assertEqual(len(TOKYO_WARDS), 23)
        self.assertEqual(len(TOKYO_CITIES), 26)

        for ward in TOKYO_WARDS:
            self.assertIn(ward.casefold(), folded, ward)
            self.assertIn(('%s-ku' % ward).casefold(), folded, '%s-ku' % ward)
            self.assertIn(
                ('%s City' % ward).casefold(), folded, '%s City' % ward
            )

        for city in TOKYO_CITIES:
            self.assertIn(city.casefold(), folded, city)
            self.assertIn(
                ('%s City' % city).casefold(), folded, '%s City' % city
            )

        for neighbor in TOKYO_NEIGHBORS:
            self.assertIn(neighbor.casefold(), folded, neighbor)

        for hood in TOKYO_NEIGHBORHOODS:
            self.assertIn(hood.casefold(), folded, hood)

        # Chome noise filtered.
        self.assertNotIn('hanakoganei 6-chome', folded)
        self.assertNotIn('花小金井六丁目'.casefold(), folded)

        # Query shape: admin relations + place nodes (general, not Tokyo-only).
        ql = session.post.call_args.kwargs['data']['data']
        self.assertIn('boundary', ql)
        self.assertIn('admin_level', ql)
        self.assertIn('place', ql)

    def test_overpass_falls_back_to_next_mirror_on_502(self):
        session = MagicMock()
        bad = MagicMock()
        bad.status_code = 502
        bad.text = 'at capacity'
        bad.headers = {'Content-Type': 'text/html'}
        bad.raise_for_status.side_effect = Exception('502')

        # First mirror 502 → requests raises; our helper calls raise_for_status.
        import requests as req_lib

        def fake_post(url, data=None, headers=None, timeout=None):
            if 'primary' in url:
                response = MagicMock()
                response.status_code = 502
                response.text = 'busy'
                response.headers = {'Content-Type': 'text/html'}
                response.raise_for_status.side_effect = req_lib.HTTPError(
                    '502'
                )
                return response
            return _ok_response({
                'elements': [{
                    'type': 'node',
                    'tags': {
                        'place': 'neighbourhood',
                        'name:en': 'Harajuku',
                        'name': '原宿',
                    },
                }]
            })

        session.post.side_effect = fake_post
        with patch('c_admin.gazetteer_suggest.time.sleep', return_value=None):
            names = suggest_osm_aliases(
                'Tokyo',
                lat=35.68,
                lng=139.76,
                radius_m=40000,
                session=session,
                overpass_urls=[
                    'https://primary.example/interpreter',
                    'https://mirror.example/interpreter',
                ],
            )
        self.assertIn('Harajuku', names)
        self.assertEqual(session.post.call_count, 2)


class TokyoSuggestApiAcceptanceTests(TestCase):
    def setUp(self):
        u = User.objects.create(email='tokyo-bar@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')

    def _auth(self):
        return {'HTTP_AUTHORIZATION': 'Token ' + self.tok}

    @patch('c_admin.views.suggest_osm_aliases')
    @patch('c_admin.views.suggest_neighborhood_aliases')
    def test_suggest_endpoint_surfaces_osm_ward_variants(
            self, mock_places, mock_osm):
        # Places sparse (live Tokyo symptom); OSM discovery carries the bar.
        mock_places.return_value = ['Shimokitazawa', 'Tokio']
        mock_osm.return_value = [
            'Shibuya', 'Shibuya-ku', 'Shibuya City',
            'Mitaka', 'Mitaka City',
            'Yokohama',
            'Harajuku',
        ]
        res = self.client.get(
            '/v1/admin/cities/suggest/',
            {
                'name': 'Tokyo',
                'lat': '35.68',
                'lng': '139.76',
                'radius_miles': '31',
            },
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        chips = body['places_suggestions']
        self.assertIn('Shibuya-ku', chips)
        self.assertIn('Mitaka City', chips)
        self.assertIn('Harajuku', chips)
        # LAF-157: kana fills + local Places pass show up in sources; Places
        # / OSM counts stay the default-pass tallies.
        self.assertEqual(body['suggestion_sources']['places'], 2)
        self.assertEqual(body['suggestion_sources']['osm'], 7)
        self.assertGreaterEqual(
            body['suggestion_sources']['local_scripts'], 1,
        )
        self.assertIn('シブヤ', chips)
        self.assertIn('ハラジュク', chips)
