"""On-demand geocode persist onto Venue (LAF-171)."""
from django.test import TestCase
from rest_framework.test import APIRequestFactory

from c_admin.models import GeocodingCache
from c_admin.views import persist_venue_geocode
from event.models import Event, Venue
from event.serializers import EventSerializer
from event.venue_coords import (
    coords_for_venue,
    persist_venue_coords,
    venue_address_candidates,
)


class PersistVenueCoordsHelperTests(TestCase):
    def test_fill_empty_writes_venue_and_cache_keyed_by_address(self):
        venue = Venue.objects.create(
            name='Club Harlem', address='1 Sunset Blvd')
        wrote_venue, wrote_cache = persist_venue_coords(
            venue, 35.75, 139.7, address='1 Sunset Blvd')
        venue.refresh_from_db()
        self.assertTrue(wrote_venue)
        self.assertTrue(wrote_cache)
        self.assertEqual(venue.latitude, 35.75)
        self.assertEqual(venue.longitude, 139.7)
        self.assertTrue(
            GeocodingCache.objects.filter(address='1 Sunset Blvd').exists())

    def test_does_not_overwrite_existing_pin(self):
        venue = Venue.objects.create(
            name='Near',
            address='1 Sunset',
            latitude=34.0,
            longitude=-118.0,
        )
        wrote_venue, _wrote_cache = persist_venue_coords(
            venue, 1.0, 2.0, address='1 Sunset')
        venue.refresh_from_db()
        self.assertFalse(wrote_venue)
        self.assertEqual(venue.latitude, 34.0)
        self.assertEqual(venue.longitude, -118.0)

    def test_does_not_persist_los_angeles_city_pin(self):
        venue = Venue.objects.create(
            name='Love Hour',
            address='532 S Western Ave',
            city='Los Angeles',
        )
        wrote_venue, wrote_cache = persist_venue_coords(
            venue, 34.0549076, -118.242643,
            address='532 S Western Ave')
        venue.refresh_from_db()
        self.assertFalse(wrote_venue)
        self.assertFalse(wrote_cache)
        self.assertIsNone(venue.latitude)
        self.assertIsNone(venue.longitude)
        self.assertFalse(
            GeocodingCache.objects.filter(
                address='532 S Western Ave').exists())

    def test_empty_address_does_not_write_a_city_pin(self):
        venue = Venue.objects.create(name='Love Hour', city='Los Angeles')
        wrote_venue, wrote_cache = persist_venue_coords(
            venue, 34.0549076, -118.242643,
            address='Los Angeles, CA, USA')
        venue.refresh_from_db()
        self.assertFalse(wrote_venue)
        self.assertFalse(wrote_cache)
        self.assertIsNone(venue.latitude)
        self.assertIsNone(venue.longitude)
        self.assertFalse(
            GeocodingCache.objects.filter(
                address='Los Angeles, CA, USA').exists())

    def test_empty_address_does_not_persist_even_real_coords(self):
        venue = Venue.objects.create(name='Love Hour', city='Los Angeles')
        wrote_venue, wrote_cache = persist_venue_coords(
            venue, 34.0643252, -118.3085956,
            address='Love Hour, Los Angeles, CA, USA')
        venue.refresh_from_db()
        self.assertFalse(wrote_venue)
        self.assertFalse(wrote_cache)
        self.assertIsNone(venue.latitude)
        self.assertIsNone(venue.longitude)

    def test_overwrites_stored_los_angeles_city_pin_with_real_coords(self):
        venue = Venue.objects.create(
            name='Love Hour',
            address='532 S Western Ave',
            city='Los Angeles',
            latitude=34.0549076,
            longitude=-118.242643,
        )
        wrote_venue, _wrote_cache = persist_venue_coords(
            venue, 34.0643252, -118.3085956,
            address='532 S Western Ave')
        venue.refresh_from_db()
        self.assertTrue(wrote_venue)
        self.assertEqual(venue.latitude, 34.0643252)
        self.assertEqual(venue.longitude, -118.3085956)

    def test_persist_cache_key_is_the_venue_address(self):
        venue = Venue.objects.create(
            name='Post Mix Film Lab / Siphonophore',
            address='5662 Hollywood Blvd, Los Angeles, CA 90028',
            city='Los Angeles',
        )
        persist_venue_coords(
            venue, 34.1015481, -118.3135006,
            address='Post Mix Film Lab / Siphonophore, Los Angeles, CA, USA')
        self.assertTrue(
            GeocodingCache.objects.filter(
                address='5662 Hollywood Blvd, Los Angeles, CA 90028'
            ).exists())
        self.assertFalse(
            GeocodingCache.objects.filter(
                address=(
                    'Post Mix Film Lab / Siphonophore, Los Angeles, CA, USA'
                )
            ).exists())


class VenueAddressCandidatesMetroTests(TestCase):
    def test_name_plus_metro_hint_is_not_a_lookup_key(self):
        venue = Venue(name='Blue Note')
        self.assertEqual(
            venue_address_candidates(venue, metro_hint='Tokyo'),
            [],
        )


class StoredCoordsIgnoredTests(TestCase):
    def test_coords_for_venue_ignores_stored_columns(self):
        venue = Venue.objects.create(
            name='Cached',
            address='1 Sunset',
            city='Los Angeles',
            latitude=34.2,
            longitude=-118.4,
        )
        GeocodingCache.objects.create(
            address='1 Sunset',
            latitude=34.09,
            longitude=-118.36,
        )
        self.assertEqual(coords_for_venue(venue), (34.09, -118.36))

    def test_serializer_omits_stored_lat_lng_without_address_cache(self):
        venue = Venue.objects.create(
            name='Pin',
            address='1 Sunset',
            latitude=35.0,
            longitude=139.0,
        )
        event = Event.objects.create(
            name='Night', venue=venue, is_event=True, forLocation='Tokyo')
        data = EventSerializer(event).data
        self.assertIsNone(data['venue'].get('latitude'))
        self.assertIsNone(data['venue'].get('longitude'))


class PersistVenueGeocodeEndpointTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()

    def test_post_persists_fill_empty(self):
        venue = Venue.objects.create(name='darling', address='1 Sunset')
        request = self.factory.post(
            '/v1/admin/geocode/persist/',
            {
                'venue_id': venue.id,
                'latitude': 34.09,
                'longitude': -118.36,
                'address': '1 Sunset',
            },
            format='json',
        )
        response = persist_venue_geocode(request)
        self.assertEqual(response.status_code, 200)
        venue.refresh_from_db()
        self.assertEqual(venue.latitude, 34.09)
        self.assertEqual(venue.longitude, -118.36)
        body = response.data
        payload = body.get('data', body)
        self.assertTrue(payload.get('wrote_venue'))

    def test_post_refuses_los_angeles_city_pin(self):
        venue = Venue.objects.create(
            name='Love Hour', address='532 S Western Ave')
        request = self.factory.post(
            '/v1/admin/geocode/persist/',
            {
                'venue_id': venue.id,
                'latitude': 34.0549076,
                'longitude': -118.242643,
                'address': '532 S Western Ave',
            },
            format='json',
        )
        response = persist_venue_geocode(request)
        self.assertEqual(response.status_code, 200)
        venue.refresh_from_db()
        self.assertIsNone(venue.latitude)
        self.assertIsNone(venue.longitude)
        body = response.data
        payload = body.get('data', body)
        self.assertFalse(payload.get('wrote_venue'))

    def test_post_refuses_empty_address_city_pin(self):
        venue = Venue.objects.create(name='Love Hour', city='Los Angeles')
        request = self.factory.post(
            '/v1/admin/geocode/persist/',
            {
                'venue_id': venue.id,
                'latitude': 34.0549076,
                'longitude': -118.242643,
                'address': 'Los Angeles, CA, USA',
            },
            format='json',
        )
        response = persist_venue_geocode(request)
        self.assertEqual(response.status_code, 200)
        venue.refresh_from_db()
        self.assertIsNone(venue.latitude)
        self.assertIsNone(venue.longitude)
        body = response.data
        payload = body.get('data', body)
        self.assertFalse(payload.get('wrote_venue'))
        self.assertFalse(payload.get('wrote_cache'))
