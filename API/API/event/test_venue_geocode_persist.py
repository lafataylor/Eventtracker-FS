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
    def test_fill_empty_writes_venue_and_cache(self):
        venue = Venue.objects.create(name='Club Harlem')
        wrote_venue, wrote_cache = persist_venue_coords(
            venue, 35.75, 139.7, address='Club Harlem, Tokyo')
        venue.refresh_from_db()
        self.assertTrue(wrote_venue)
        self.assertTrue(wrote_cache)
        self.assertEqual(venue.latitude, 35.75)
        self.assertEqual(venue.longitude, 139.7)
        self.assertTrue(
            GeocodingCache.objects.filter(
                address='Club Harlem, Tokyo').exists())

    def test_does_not_overwrite_existing_pin(self):
        venue = Venue.objects.create(
            name='Near', latitude=34.0, longitude=-118.0)
        wrote_venue, _wrote_cache = persist_venue_coords(
            venue, 1.0, 2.0, address='Near, Los Angeles')
        venue.refresh_from_db()
        self.assertFalse(wrote_venue)
        self.assertEqual(venue.latitude, 34.0)
        self.assertEqual(venue.longitude, -118.0)

    def test_does_not_persist_los_angeles_city_pin(self):
        venue = Venue.objects.create(name='Love Hour', city='Los Angeles')
        wrote_venue, wrote_cache = persist_venue_coords(
            venue, 34.0549076, -118.242643,
            address='Love Hour, Los Angeles, CA, USA')
        venue.refresh_from_db()
        self.assertFalse(wrote_venue)
        self.assertFalse(wrote_cache)
        self.assertIsNone(venue.latitude)
        self.assertIsNone(venue.longitude)
        self.assertFalse(
            GeocodingCache.objects.filter(
                address='Love Hour, Los Angeles, CA, USA').exists())

    def test_overwrites_stored_los_angeles_city_pin_with_real_coords(self):
        venue = Venue.objects.create(
            name='Love Hour',
            city='Los Angeles',
            latitude=34.0549076,
            longitude=-118.242643,
        )
        wrote_venue, _wrote_cache = persist_venue_coords(
            venue, 34.0643252, -118.3085956,
            address='Love Hour, Los Angeles, CA, USA')
        venue.refresh_from_db()
        self.assertTrue(wrote_venue)
        self.assertEqual(venue.latitude, 34.0643252)
        self.assertEqual(venue.longitude, -118.3085956)


class VenueAddressCandidatesMetroTests(TestCase):
    def test_name_plus_metro_hint_when_city_empty(self):
        venue = Venue(name='Blue Note')
        self.assertEqual(
            venue_address_candidates(venue, metro_hint='Tokyo'),
            ['Blue Note, Tokyo', 'Blue Note'],
        )


class StoredCoordsPreferredTests(TestCase):
    def test_coords_for_venue_prefers_stored_columns(self):
        venue = Venue.objects.create(
            name='Cached',
            address='1 Sunset',
            city='Los Angeles',
            latitude=34.2,
            longitude=-118.4,
        )
        GeocodingCache.objects.create(
            address='1 Sunset, Los Angeles',
            latitude=1.0,
            longitude=2.0,
        )
        self.assertEqual(coords_for_venue(venue), (34.2, -118.4))

    def test_serializer_includes_stored_lat_lng(self):
        venue = Venue.objects.create(
            name='Pin', latitude=35.0, longitude=139.0)
        event = Event.objects.create(
            name='Night', venue=venue, is_event=True, forLocation='Tokyo')
        data = EventSerializer(event).data
        self.assertEqual(data['venue']['latitude'], 35.0)
        self.assertEqual(data['venue']['longitude'], 139.0)


class PersistVenueGeocodeEndpointTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()

    def test_post_persists_fill_empty(self):
        venue = Venue.objects.create(name='darling')
        request = self.factory.post(
            '/v1/admin/geocode/persist/',
            {
                'venue_id': venue.id,
                'latitude': 34.09,
                'longitude': -118.36,
                'address': 'darling, Los Angeles',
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
        venue = Venue.objects.create(name='Love Hour')
        request = self.factory.post(
            '/v1/admin/geocode/persist/',
            {
                'venue_id': venue.id,
                'latitude': 34.0549076,
                'longitude': -118.242643,
                'address': 'Love Hour, Los Angeles, CA, USA',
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
