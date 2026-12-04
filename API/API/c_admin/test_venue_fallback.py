"""Venue-from-Instagram-account fallback (LAF-152). No Google spend — mocked."""

from unittest.mock import MagicMock

import jwt
from django.test import SimpleTestCase, TestCase

from c_admin.models import Account, AccountDetail
from c_auth.models import User
from c_admin.venue_fallback import (
    apply_venue_account_fallback,
    looks_like_venue_account,
    normalize_instagram_handle,
    places_lookup_venue_name,
    venue_label_from_account,
)
from event.models import Event


class HeuristicTests(SimpleTestCase):
    def test_club_handle_looks_like_venue(self):
        self.assertTrue(looks_like_venue_account('clubteegee'))
        self.assertTrue(looks_like_venue_account('sound_nightclub'))
        # Famous room with no venue token still needs a cue (display/category).
        self.assertTrue(looks_like_venue_account(
            'renate', business_category='Night Club'))
        self.assertFalse(looks_like_venue_account('renate_berlin'))

    def test_dj_handle_does_not(self):
        self.assertFalse(looks_like_venue_account('nuge666'))
        self.assertFalse(looks_like_venue_account('diplo'))
        self.assertFalse(looks_like_venue_account('some_dj_official'))

    def test_promoter_events_token_alone_is_not_venue(self):
        self.assertFalse(looks_like_venue_account('downtown_events'))
        self.assertFalse(looks_like_venue_account('foomusic'))

    def test_display_name_can_mark_venue(self):
        self.assertTrue(looks_like_venue_account(
            'jupitercdmx', display_name='Jupiter Club'))
        self.assertTrue(looks_like_venue_account(
            'x', business_category='Night Club'))

    def test_label_prefers_display_name(self):
        self.assertEqual(
            venue_label_from_account('clubteegee', display_name='Club Tee Gee'),
            'Club Tee Gee')
        self.assertEqual(
            venue_label_from_account('clubteegee'), 'clubteegee')

    def test_normalize_handle(self):
        self.assertEqual(
            normalize_instagram_handle('@ClubTeeGee'), 'clubteegee')
        self.assertEqual(
            normalize_instagram_handle(
                'https://www.instagram.com/clubteegee/'),
            'clubteegee')


class ApplyFallbackTests(SimpleTestCase):
    def test_leaves_existing_venue_alone(self):
        data, src = apply_venue_account_fallback(
            {'name': 'Printed Venue'},
            poster_handle='clubteegee',
            places_lookup=False)
        self.assertEqual(data['name'], 'Printed Venue')
        self.assertIsNone(src)

    def test_fills_from_display_name_when_venue_like(self):
        data, src = apply_venue_account_fallback(
            {},
            poster_handle='clubteegee',
            display_name='Club Tee Gee',
            places_lookup=False)
        self.assertEqual(data['name'], 'Club Tee Gee')
        self.assertEqual(src, 'display_name')

    def test_fills_from_handle_when_venue_like_and_no_display(self):
        data, src = apply_venue_account_fallback(
            {},
            poster_handle='clubteegee',
            places_lookup=False)
        self.assertEqual(data['name'], 'clubteegee')
        self.assertEqual(src, 'handle')

    def test_personal_account_stays_empty(self):
        data, src = apply_venue_account_fallback(
            {},
            poster_handle='nuge666',
            display_name='Nuge',
            places_lookup=False)
        self.assertFalse(any(data.values()))
        self.assertIsNone(src)

    def test_places_hit_when_compatible(self):
        session = MagicMock()
        response = MagicMock()
        response.status_code = 200
        response.json.return_value = {
            'places': [{
                'displayName': {'text': 'Club Tee Gee'},
                'types': ['night_club', 'bar'],
                'formattedAddress': '1000 Glendale Blvd, Los Angeles',
            }]
        }
        session.post.return_value = response
        data, src = apply_venue_account_fallback(
            {},
            poster_handle='clubteegee',
            display_name='Club Tee Gee',
            city_hint='Los Angeles',
            places_lookup=True,
            api_key='test-key',
            session=session,
        )
        self.assertEqual(data['name'], 'Club Tee Gee')
        self.assertEqual(data['address'], '1000 Glendale Blvd, Los Angeles')
        self.assertEqual(src, 'places')
        session.post.assert_called()

    def test_places_rejects_unrelated_poi(self):
        session = MagicMock()
        response = MagicMock()
        response.status_code = 200
        response.json.return_value = {
            'places': [{
                'displayName': {'text': 'Random Starbucks'},
                'types': ['cafe', 'coffee_shop'],
                'formattedAddress': '1 Main St',
            }]
        }
        session.post.return_value = response
        data, src = apply_venue_account_fallback(
            {},
            poster_handle='clubteegee',
            places_lookup=True,
            api_key='test-key',
            session=session,
        )
        # Unrelated name → fall back to handle, not invent Starbucks.
        self.assertEqual(data['name'], 'clubteegee')
        self.assertEqual(src, 'handle')

    def test_places_lookup_no_key_returns_none(self):
        self.assertIsNone(places_lookup_venue_name('Club Tee Gee', api_key=''))
        self.assertIsNone(places_lookup_venue_name('Club Tee Gee', api_key=None))


class AdminEventVenueFallbackTests(TestCase):
    def setUp(self):
        u = User.objects.create(email='venue-fb@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')
        Account.objects.create(user='clubteegee', is_personal=True)

    def _post(self, payload):
        return self.client.post(
            '/v1/admin/event/',
            data={'events': [payload]},
            content_type='application/json',
            HTTP_AUTHORIZATION='Token ' + self.tok,
        )

    def test_null_venue_from_venue_account_gets_handle(self):
        response = self._post({
            'name': 'Late Nite Tip',
            'artist': 'nuge666',
            'isEvent': True,
            'is_duplicate': False,
            'poster': 'clubteegee',
            'forLocation': 'Los Angeles',
            'shortcode': 'DgVenueFb1',
            'sourceSlideIndex': 0,
            'sourceOrdinal': 0,
            'timestamp': '12-04-2026',
            'startDate': '12-04-2026',
            'venue': {'name': None, 'address': None, 'city': None,
                      'state': None, 'country': None},
        })
        self.assertEqual(response.status_code, 200)
        event = Event.objects.get(shortcode='DgVenueFb1')
        self.assertIsNotNone(event.venue)
        self.assertEqual(event.venue.name, 'clubteegee')

    def test_account_detail_still_wins(self):
        acct = Account.objects.get(user='clubteegee')
        AccountDetail.objects.create(
            account=acct, field_name='venue_name', value='Club Tee Gee',
            mode='fallback')
        response = self._post({
            'name': 'Holiday Mix',
            'isEvent': True,
            'is_duplicate': False,
            'poster': 'clubteegee',
            'shortcode': 'DgVenueFb2',
            'sourceSlideIndex': 0,
            'sourceOrdinal': 0,
            'timestamp': '12-05-2026',
            'startDate': '12-05-2026',
            'venue': {},
        })
        self.assertEqual(response.status_code, 200)
        event = Event.objects.get(shortcode='DgVenueFb2')
        self.assertEqual(event.venue.name, 'Club Tee Gee')

    def test_dj_poster_does_not_invent_venue(self):
        Account.objects.create(user='nuge666', is_personal=True)
        response = self._post({
            'name': 'Guest Set',
            'isEvent': True,
            'is_duplicate': False,
            'poster': 'nuge666',
            'shortcode': 'DgVenueFb3',
            'sourceSlideIndex': 0,
            'sourceOrdinal': 0,
            'timestamp': '12-06-2026',
            'startDate': '12-06-2026',
            'venue': {},
        })
        self.assertEqual(response.status_code, 200)
        event = Event.objects.get(shortcode='DgVenueFb3')
        self.assertIsNone(event.venue)

    def test_display_name_on_ingest(self):
        response = self._post({
            'name': 'Anniversary',
            'isEvent': True,
            'is_duplicate': False,
            'poster': 'clubteegee',
            'posterDisplayName': 'Club Tee Gee',
            'forLocation': 'Los Angeles',
            'shortcode': 'DgVenueFb4',
            'sourceSlideIndex': 0,
            'sourceOrdinal': 0,
            'timestamp': '12-07-2026',
            'startDate': '12-07-2026',
            'venue': {},
        })
        self.assertEqual(response.status_code, 200)
        event = Event.objects.get(shortcode='DgVenueFb4')
        self.assertEqual(event.venue.name, 'Club Tee Gee')
