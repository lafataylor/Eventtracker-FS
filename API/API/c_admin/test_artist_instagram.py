"""Artist Instagram handles — extraction merge + ingest (LAF-152)."""

import json

import jwt
from django.test import SimpleTestCase, TestCase

from c_admin.artist_instagram import (
    build_artist_instagram_entries,
    handles_from_caption_for_artists,
    normalize_handle,
    parse_artist_instagram,
    serialize_artist_instagram,
)
from c_admin.models import Account
from c_admin.test_extraction import mk_event
from c_admin.extraction import to_api_payload
from c_auth.models import User
from event.models import Event


class NormalizeAndCaptionTests(SimpleTestCase):
    def test_normalize_handle(self):
        self.assertEqual(normalize_handle('@DJ_Foo'), 'dj_foo')
        self.assertEqual(
            normalize_handle('https://instagram.com/oraj_music/'),
            'oraj_music')
        self.assertEqual(normalize_handle('instagram.com/p/AbC'), '')

    def test_caption_name_handle_pairs(self):
        artists = ['Nuge', 'Oraj']
        caption = 'Lineup: Nuge (@nuge666) · Oraj (@oraj_music) at @clubteegee'
        found = handles_from_caption_for_artists(artists, caption)
        self.assertEqual(found['Nuge'], 'nuge666')
        self.assertEqual(found['Oraj'], 'oraj_music')
        # Venue @mention must not become an artist handle.
        self.assertNotIn('clubteegee', found.values())

    def test_bare_venue_mention_ignored_without_artist_name(self):
        artists = ['Diplo']
        caption = 'Tonight at @sound_nightclub with friends'
        self.assertEqual(handles_from_caption_for_artists(artists, caption), {})

    def test_artist_name_is_handle(self):
        artists = ['nuge666']
        caption = 'ft. @nuge666 and more'
        self.assertEqual(
            handles_from_caption_for_artists(artists, caption),
            {'nuge666': 'nuge666'})


class BuildEntriesTests(SimpleTestCase):
    def test_model_handles_aligned(self):
        entries = build_artist_instagram_entries(
            ['Nuge', 'Oraj'],
            artist_handles=['nuge666', ''],
            caption='Oraj (@oraj_music) tonight',
        )
        self.assertEqual(entries, [
            {'name': 'Nuge', 'handle': 'nuge666'},
            {'name': 'Oraj', 'handle': 'oraj_music'},
        ])

    def test_does_not_invent(self):
        entries = build_artist_instagram_entries(
            ['Mystery Act'], artist_handles=[''], caption='great night')
        self.assertEqual(entries, [])

    def test_serialize_roundtrip(self):
        raw = serialize_artist_instagram([
            {'name': 'Nuge', 'handle': 'nuge666'}])
        self.assertEqual(parse_artist_instagram(raw), [
            {'name': 'Nuge', 'handle': 'nuge666'}])


class ToApiPayloadArtistIgTests(SimpleTestCase):
    def test_payload_includes_artist_instagram_json(self):
        ev = mk_event(
            event_name='Late Nite',
            artists=['Nuge', 'Oraj'],
            artist_handles=['nuge666', 'oraj_music'],
        )
        p = to_api_payload(
            ev, shortcode='abc', slide_index=0, ordinal=0,
            post_link='L', image_url='I', poster='clubteegee',
            caption='Nuge (@nuge666)')
        data = json.loads(p['artist_instagram'])
        self.assertEqual(data[0]['handle'], 'nuge666')
        self.assertEqual(data[1]['handle'], 'oraj_music')


class AdminEventArtistIgTests(TestCase):
    def setUp(self):
        u = User.objects.create(email='artist-ig@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')
        Account.objects.create(user='clubteegee', is_personal=True)

    def test_stores_artist_instagram(self):
        payload = {
            'name': 'Late Nite Tip',
            'artist': 'Nuge, Oraj',
            'artist_instagram': json.dumps([
                {'name': 'Nuge', 'handle': 'nuge666'},
                {'name': 'Oraj', 'handle': 'oraj_music'},
            ]),
            'isEvent': True,
            'is_duplicate': False,
            'poster': 'clubteegee',
            'shortcode': 'DgArtistIg1',
            'sourceSlideIndex': 0,
            'sourceOrdinal': 0,
            'timestamp': '12-04-2026',
            'startDate': '12-04-2026',
            'venue': {'name': 'Club Tee Gee'},
        }
        res = self.client.post(
            '/v1/admin/event/',
            data={'events': [payload]},
            content_type='application/json',
            HTTP_AUTHORIZATION='Token ' + self.tok,
        )
        self.assertEqual(res.status_code, 200)
        event = Event.objects.get(shortcode='DgArtistIg1')
        links = parse_artist_instagram(event.artist_instagram)
        self.assertEqual(
            [x['handle'] for x in links], ['nuge666', 'oraj_music'])
