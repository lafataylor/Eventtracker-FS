"""City timezone save, lookup, and public registry (owner 2026-12-31).

A served city stores an IANA zone. Saving with a map pin looks the zone up
from that pin. No pin leaves the zone empty — never invent America/Los_Angeles.
A new city must get the right zone without a code change.
"""
import jwt
from django.test import TestCase

from c_admin.city_registry import create_served_city, find_served_city, list_served_cities
from c_admin.models import ServedCity
from c_admin.timezone_lookup import timezone_from_pin
from c_auth.models import User


class TimezoneLookupTests(TestCase):
    def test_tokyo_pin_resolves_asia_tokyo(self):
        self.assertEqual(timezone_from_pin(35.68, 139.76), 'Asia/Tokyo')

    def test_builtin_pins_resolve_without_a_name_map(self):
        self.assertEqual(timezone_from_pin(34.0522, -118.2437), 'America/Los_Angeles')
        self.assertEqual(timezone_from_pin(19.4326, -99.1332), 'America/Mexico_City')
        self.assertEqual(timezone_from_pin(52.5163, 13.3777), 'Europe/Berlin')
        self.assertEqual(timezone_from_pin(-8.6705, 115.2126), 'Asia/Makassar')

    def test_border_pins_follow_the_land_under_the_pin(self):
        # Nearest zone.tab city is not enough: Seattle's nearest principal
        # location is Vancouver, and San Diego's is Tijuana.
        self.assertEqual(timezone_from_pin(47.6062, -122.3321), 'America/Los_Angeles')
        self.assertEqual(timezone_from_pin(32.7157, -117.1611), 'America/Los_Angeles')
        self.assertEqual(timezone_from_pin(32.5149, -117.0382), 'America/Tijuana')
        self.assertEqual(timezone_from_pin(45.5152, -122.6784), 'America/Los_Angeles')


class CityTimezoneSaveTests(TestCase):
    def test_saving_tokyo_pin_stores_asia_tokyo_without_client_zone(self):
        row = create_served_city(
            'Tokyo',
            center_lat=35.68,
            center_lng=139.76,
        )
        self.assertEqual(row['timezone'], 'Asia/Tokyo')
        stored = ServedCity.objects.get(name='Tokyo')
        self.assertEqual(stored.timezone, 'Asia/Tokyo')

    def test_saving_without_pin_does_not_invent_pacific(self):
        row = create_served_city('Nowhere')
        self.assertIn(row.get('timezone'), (None, ''))
        stored = ServedCity.objects.get(name='Nowhere')
        self.assertIn(stored.timezone, (None, ''))
        self.assertNotEqual(stored.timezone, 'America/Los_Angeles')

    def test_manual_override_is_stored(self):
        row = create_served_city(
            'Border Town',
            center_lat=31.7619,
            center_lng=-106.4850,
            timezone='America/Denver',
        )
        self.assertEqual(row['timezone'], 'America/Denver')

    def test_unknown_timezone_is_rejected(self):
        with self.assertRaises(ValueError):
            create_served_city(
                'Bad Zone',
                center_lat=35.68,
                center_lng=139.76,
                timezone='Not/A_Zone',
            )

    def test_new_city_needs_no_builtin_timezone_list(self):
        row = create_served_city(
            'Osaka',
            center_lat=34.6937,
            center_lng=135.5023,
        )
        self.assertEqual(row['timezone'], 'Asia/Tokyo')
        names = [r['name'] for r in list_served_cities()]
        self.assertIn('Osaka', names)

    def test_existing_pinned_city_gets_lookup_once(self):
        ServedCity.objects.create(
            name='Lisbon',
            center_lat=38.7223,
            center_lng=-9.1393,
            timezone=None,
        )
        row = find_served_city('Lisbon')
        self.assertEqual(row['timezone'], 'Europe/Lisbon')
        stored = ServedCity.objects.get(name='Lisbon')
        self.assertEqual(stored.timezone, 'Europe/Lisbon')

    def test_builtins_expose_timezone_from_their_pins(self):
        by_slug = {row['slug']: row for row in list_served_cities()}
        self.assertEqual(by_slug['losangeles']['timezone'], 'America/Los_Angeles')
        self.assertEqual(by_slug['mexicocity']['timezone'], 'America/Mexico_City')
        self.assertEqual(by_slug['berlin']['timezone'], 'Europe/Berlin')
        self.assertEqual(by_slug['bali']['timezone'], 'Asia/Makassar')


class CityTimezoneApiTests(TestCase):
    def setUp(self):
        u = User.objects.create(email='tz@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')

    def _auth(self):
        return {'HTTP_AUTHORIZATION': 'Token ' + self.tok}

    def test_public_served_cities_include_timezone(self):
        pub = self.client.get('/v1/event/served-cities/')
        self.assertEqual(pub.status_code, 200)
        by_slug = {row['slug']: row for row in pub.json()}
        self.assertEqual(by_slug['losangeles']['timezone'], 'America/Los_Angeles')
        self.assertEqual(by_slug['berlin']['timezone'], 'Europe/Berlin')

    def test_post_with_tokyo_pin_returns_asia_tokyo(self):
        res = self.client.post(
            '/v1/admin/cities/',
            data={
                'name': 'Tokyo',
                'center_lat': 35.68,
                'center_lng': 139.76,
            },
            content_type='application/json',
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['timezone'], 'Asia/Tokyo')
        pub = self.client.get('/v1/event/served-cities/')
        by_slug = {row['slug']: row for row in pub.json()}
        self.assertEqual(by_slug['tokyo']['timezone'], 'Asia/Tokyo')

    def test_post_without_pin_leaves_timezone_empty(self):
        res = self.client.post(
            '/v1/admin/cities/',
            data={'name': 'Unpinned'},
            content_type='application/json',
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn(res.json().get('timezone'), (None, ''))

    def test_pin_lookup_endpoint_returns_zone(self):
        res = self.client.get(
            '/v1/admin/cities/timezone/',
            {'lat': '35.68', 'lng': '139.76'},
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['timezone'], 'Asia/Tokyo')
