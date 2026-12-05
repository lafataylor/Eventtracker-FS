"""Served-city registry + admin New city… API (LAF-141, 2026-12-04)."""
import jwt
from django.test import TestCase

from c_admin.city_registry import (
    city_slug,
    create_served_city,
    list_served_cities,
    served_metro_areas,
    served_city_names,
)
from c_admin.models import ServedCity
from c_admin.post_ingest import names_a_place, served_metro_for
from c_auth.models import User
from event.admin_inbox import admin_events_cities, normalize_admin_city
from event.dedupe import forlocation_metros


class CityRegistryTests(TestCase):
    def test_builtins_present_without_db_rows(self):
        names = served_city_names()
        self.assertEqual(
            names,
            ('Los Angeles', 'Mexico City', 'Berlin', 'Bali'),
        )
        self.assertEqual(ServedCity.objects.count(), 0)

    def test_create_city_feeds_drop_filter_and_admin_lists(self):
        create_served_city(
            'Bogotá',
            center_lat=4.711,
            center_lng=-74.0721,
            aliases=['Chapinero', 'Zona T'],
        )
        self.assertIn('Bogotá', served_city_names())
        self.assertEqual(served_metro_for('Chapinero'), 'Bogotá')
        self.assertEqual(served_metro_for('Bogotá'), 'Bogotá')
        self.assertIn('Bogotá', admin_events_cities())
        self.assertEqual(normalize_admin_city('bogota'), 'Bogotá')
        self.assertEqual(
            forlocation_metros('Bogotá'),
            frozenset({'Bogotá'}),
        )
        areas = served_metro_areas()
        self.assertIn('bogotá', [a.casefold() for a in areas['Bogotá']])

    def test_empty_aliases_still_keep_city_name(self):
        create_served_city('Lisbon', center_lat=38.72, center_lng=-9.14)
        self.assertEqual(served_metro_for('Lisbon'), 'Lisbon')
        self.assertIsNone(served_metro_for('Hamburg'))

    def test_builtin_aliases_unchanged(self):
        self.assertEqual(served_metro_for('Uluwatu'), 'Bali')
        self.assertEqual(served_metro_for('CDMX'), 'Mexico City')

    def test_listed_aliases_match_in_any_script(self):
        # 2026-12-04 LAF-156: [^a-z0-9]+ emptied non-Latin aliases so listed
        # local-script names never matched. Any listed alias must match
        # (Unicode letters preserved). No transliteration converter.
        create_served_city(
            'Tokyo',
            center_lat=35.68,
            center_lng=139.76,
            aliases=['渋谷', '下北沢', 'Shibuya', 'Shimokitazawa'],
        )
        self.assertEqual(served_metro_for('渋谷'), 'Tokyo')
        self.assertEqual(served_metro_for('下北沢'), 'Tokyo')
        self.assertEqual(served_metro_for('Shibuya'), 'Tokyo')
        self.assertEqual(served_metro_for('Shimokitazawa'), 'Tokyo')
        # Latin short-alias / accent rules stay the same.
        self.assertEqual(served_metro_for('LA'), 'Los Angeles')
        self.assertEqual(served_metro_for('Neukölln'), 'Berlin')
        self.assertIsNone(served_metro_for('La Paz'))
        self.assertFalse(names_a_place('TBA'))
        self.assertFalse(names_a_place(''))
        self.assertTrue(names_a_place('渋谷'))
        # Slug helpers must not collapse local-script names to empty.
        self.assertEqual(city_slug('渋谷'), '渋谷')
        self.assertEqual(city_slug('Tokyo'), 'tokyo')


class AdminCitiesApiTests(TestCase):
    def setUp(self):
        u = User.objects.create(email='cities@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')

    def _auth(self):
        return {'HTTP_AUTHORIZATION': 'Token ' + self.tok}

    def test_list_includes_builtins(self):
        res = self.client.get('/v1/admin/cities/', **self._auth())
        self.assertEqual(res.status_code, 200)
        names = [row['name'] for row in res.json()]
        self.assertEqual(
            names[:4],
            ['Los Angeles', 'Mexico City', 'Berlin', 'Bali'],
        )
        self.assertEqual(res.json()[0]['places_suggestions'], [])

    def test_post_creates_city_and_public_centers(self):
        res = self.client.post(
            '/v1/admin/cities/',
            data={
                'name': 'New York',
                'center_lat': 40.7128,
                'center_lng': -74.006,
                'aliases': ['Brooklyn', 'Williamsburg'],
            },
            content_type='application/json',
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body['name'], 'New York')
        self.assertAlmostEqual(body['center_lat'], 40.7128)
        self.assertIn('Brooklyn', body['aliases'])

        pub = self.client.get('/v1/event/served-cities/')
        self.assertEqual(pub.status_code, 200)
        by_slug = {row['slug']: row for row in pub.json()}
        self.assertIn('newyork', by_slug)
        self.assertAlmostEqual(by_slug['newyork']['lat'], 40.7128)

    def test_put_updates_aliases(self):
        created = create_served_city('Portland', center_lat=45.5, center_lng=-122.6)
        res = self.client.put(
            '/v1/admin/cities/',
            data={
                'id': created['id'],
                'aliases': ['Pearl District', 'Alberta'],
            },
            content_type='application/json',
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn('Pearl District', res.json()['aliases'])
        self.assertEqual(served_metro_for('Alberta'), 'Portland')

    def test_put_renames_tokyo_and_keeps_accounts(self):
        # 2026-12-04 LAF-162: Edit city rename must update the same row (not
        # create a second city) and move Account.forLocation with it.
        from c_admin.models import Account

        created = create_served_city(
            'Tokyo',
            center_lat=35.68,
            center_lng=139.76,
            aliases=['Shibuya', 'tea'],
        )
        Account.objects.create(user='tokyo_club', forLocation='Tokyo')
        res = self.client.put(
            '/v1/admin/cities/',
            data={
                'id': created['id'],
                'previous_name': 'Tokyo',
                'name': 'Capital',
                'aliases': ['Shibuya', 'capital'],
                'center_lat': 35.68,
                'center_lng': 139.76,
            },
            content_type='application/json',
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body['name'], 'Capital')
        self.assertEqual(body['id'], created['id'])
        self.assertIn('capital', [a.casefold() for a in body['aliases']])
        self.assertEqual(ServedCity.objects.filter(name__iexact='Tokyo').count(), 0)
        self.assertEqual(ServedCity.objects.filter(name__iexact='Capital').count(), 1)
        self.assertEqual(
            Account.objects.get(user='tokyo_club').forLocation,
            'Capital',
        )
        self.assertEqual(served_metro_for('capital'), 'Capital')

    def test_put_rename_without_id_uses_previous_name(self):
        # FE sometimes opens Edit without an id; previous_name must still
        # retarget the existing Tokyo row instead of inserting Capital.
        created = create_served_city(
            'Tokyo',
            center_lat=35.68,
            center_lng=139.76,
            aliases=['Shibuya'],
        )
        res = self.client.put(
            '/v1/admin/cities/',
            data={
                'previous_name': 'Tokyo',
                'name': 'Capital',
                'aliases': ['Shibuya', 'capital'],
            },
            content_type='application/json',
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['id'], created['id'])
        self.assertEqual(res.json()['name'], 'Capital')
        self.assertEqual(ServedCity.objects.count(), 1)

    def test_coverage_radius_miles_create_and_update(self):
        # API speaks miles; DB column remains coverage_radius_km (no RenameField).
        res = self.client.post(
            '/v1/admin/cities/',
            data={
                'name': 'Tokyo',
                'center_lat': 35.68,
                'center_lng': 139.76,
                'coverage_radius_miles': 50,
                'aliases': ['Shibuya'],
            },
            content_type='application/json',
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['coverage_radius_miles'], 50.0)
        city_id = res.json()['id']
        row = ServedCity.objects.get(id=city_id)
        self.assertAlmostEqual(row.coverage_radius_km, 80.4672, places=4)
        field_names = {f.name for f in ServedCity._meta.fields}
        self.assertIn('coverage_radius_km', field_names)
        self.assertNotIn('coverage_radius_miles', field_names)

        listed = self.client.get('/v1/admin/cities/', **self._auth())
        tokyo = next(r for r in listed.json() if r['name'] == 'Tokyo')
        self.assertEqual(tokyo['coverage_radius_miles'], 50.0)

        put = self.client.put(
            '/v1/admin/cities/',
            data={
                'id': city_id,
                'coverage_radius_miles': 60,
                'aliases': ['Shibuya', 'Harajuku'],
            },
            content_type='application/json',
            **self._auth(),
        )
        self.assertEqual(put.status_code, 200)
        self.assertEqual(put.json()['coverage_radius_miles'], 60.0)
        self.assertIn('Harajuku', put.json()['aliases'])
        row.refresh_from_db()
        self.assertAlmostEqual(row.coverage_radius_km, 96.56064, places=4)

    def test_coverage_radius_legacy_km_converted_on_create(self):
        # Older clients may still POST coverage_radius_km; API returns miles,
        # storage stays km (same column, same number).
        res = self.client.post(
            '/v1/admin/cities/',
            data={
                'name': 'Kyoto',
                'center_lat': 35.01,
                'center_lng': 135.77,
                'coverage_radius_km': 32.18688,  # exactly 20 miles
                'aliases': ['Gion'],
            },
            content_type='application/json',
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        self.assertAlmostEqual(
            res.json()['coverage_radius_miles'], 20.0, places=5
        )
        self.assertNotIn('coverage_radius_km', res.json())
        row = ServedCity.objects.get(id=res.json()['id'])
        self.assertAlmostEqual(row.coverage_radius_km, 32.18688, places=5)

    def test_existing_km_column_surfaces_as_miles(self):
        # Production rows already hold km; list/API must convert without a
        # RenameField migration (LAF-149 redo).
        obj = ServedCity.objects.create(
            name='Osaka Bay',
            center_lat=34.69,
            center_lng=135.50,
            coverage_radius_km=40.2336,  # 25 miles
        )
        listed = self.client.get('/v1/admin/cities/', **self._auth())
        self.assertEqual(listed.status_code, 200)
        row = next(r for r in listed.json() if r['id'] == obj.id)
        self.assertAlmostEqual(row['coverage_radius_miles'], 25.0, places=5)

    def test_out_of_region_miles_default_and_update(self):
        # Phase 4: per-city display threshold; blank create → 20; public API
        # exposes it; PUT can raise it without touching keep/drop.
        res = self.client.post(
            '/v1/admin/cities/',
            data={
                'name': 'Osaka',
                'center_lat': 34.69,
                'center_lng': 135.50,
                'aliases': ['Namba'],
            },
            content_type='application/json',
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['out_of_region_miles'], 20.0)
        city_id = res.json()['id']

        pub = self.client.get('/v1/event/served-cities/')
        self.assertEqual(pub.status_code, 200)
        by_slug = {row['slug']: row for row in pub.json()}
        self.assertEqual(by_slug['osaka']['out_of_region_miles'], 20.0)
        # Builtins also advertise the default so FE can merge without a deploy.
        self.assertEqual(
            by_slug['losangeles']['out_of_region_miles'], 20.0
        )

        put = self.client.put(
            '/v1/admin/cities/',
            data={
                'id': city_id,
                'out_of_region_miles': 35,
                'aliases': ['Namba', 'Umeda'],
            },
            content_type='application/json',
            **self._auth(),
        )
        self.assertEqual(put.status_code, 200)
        self.assertEqual(put.json()['out_of_region_miles'], 35.0)

        pub2 = self.client.get('/v1/event/served-cities/')
        by_slug2 = {row['slug']: row for row in pub2.json()}
        self.assertEqual(by_slug2['osaka']['out_of_region_miles'], 35.0)

        # Omitting the field on PUT must not wipe a custom threshold.
        put2 = self.client.put(
            '/v1/admin/cities/',
            data={
                'id': city_id,
                'aliases': ['Namba', 'Umeda', 'Tennoji'],
            },
            content_type='application/json',
            **self._auth(),
        )
        self.assertEqual(put2.status_code, 200)
        self.assertEqual(put2.json()['out_of_region_miles'], 35.0)
