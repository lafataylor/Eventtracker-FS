"""Fingerprint a flyer when it is saved or replaced.

Ingest used to store orig_thumb and leave image_dhash NULL. Matching reads
the stored field and never opens the picture, so Outline Wrap 103560 /
104113 stayed unmatched. 2026-12-13: hash on save. The existing
compute_image_hashes command still fills rows that are already empty.
Tests never hit the network.
"""
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

import jwt
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from c_admin.models import Account
from c_auth.models import User
from event.dedupe import DHASH_MATCH_BITS, DHASH_NEAR_BITS
from event.imagehash import dhash
from event.ingest import upsert_event
from event.models import Event
from event.test_imagehash import image_to_jpeg_bytes, make_flyer_image


FETCH = 'event.management.commands.compute_image_hashes.fetch_thumb'


class FlyerFingerprintOnSaveTests(TestCase):
    def setUp(self):
        self.acct = Account.objects.create(
            user='hash_save_acct', forLocation='Mexico City')
        self.jpeg = image_to_jpeg_bytes(make_flyer_image(seed=42), quality=95)
        self.other_jpeg = image_to_jpeg_bytes(
            make_flyer_image(seed=99), quality=95)
        self.expected = dhash(self.jpeg)
        self.other_expected = dhash(self.other_jpeg)
        user = User.objects.create(
            email='fingerprint@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': user.id}, 'secret', algorithm='HS256')

    def _defaults(self, **over):
        data = dict(
            name='Posada Outline Wrap 2026',
            poster=self.acct,
            is_event=True,
            is_duplicate=False,
            orig_thumb='https://img.example/wrap.jpg',
            start_date=timezone.now() + timedelta(days=3),
            forLocation='Mexico City',
        )
        data.update(over)
        return data

    def _upsert(self, key, defaults, overwrite=False):
        return upsert_event(
            Event, key, key.split('__')[0], 0, defaults, overwrite=overwrite)

    def _post(self, payload):
        return self.client.post(
            '/v1/admin/event/',
            data={'events': [payload]},
            content_type='application/json',
            HTTP_AUTHORIZATION='Token ' + self.tok,
        )

    def _put(self, event_id, event):
        return self.client.put(
            '/v1/admin/event/',
            data={'id': event_id, 'event': event},
            content_type='application/json',
            HTTP_AUTHORIZATION='Token ' + self.tok,
        )

    def test_upsert_create_stores_dhash_from_the_saved_flyer(self):
        with patch(FETCH, return_value=self.jpeg) as fetch:
            obj, action = self._upsert(
                'WRAPNEW__0__0', self._defaults())
        self.assertEqual(action, 'created')
        fetch.assert_called_once_with('https://img.example/wrap.jpg')
        obj.refresh_from_db()
        self.assertEqual(obj.image_dhash, self.expected)

    def test_admin_post_stores_dhash_when_the_flyer_is_saved(self):
        payload = {
            'name': 'outline WRAPPED 2026',
            'isEvent': True,
            'is_duplicate': False,
            'poster': 'hash_save_acct',
            'shortcode': 'Dgx_4Gkp0Vn',
            'sourceSlideIndex': 0,
            'sourceOrdinal': 0,
            'timestamp': '12-12-2026',
            'startDate': '12-12-2026',
            'orig_thumb': 'https://img.example/Dgx_4Gkp0Vn.jpg',
            'forLocation': 'Mexico City',
            'venue': {'name': 'Oaxaca 99'},
        }
        with patch(FETCH, return_value=self.jpeg):
            res = self._post(payload)
        self.assertEqual(res.status_code, 200)
        event = Event.objects.get(shortcode='Dgx_4Gkp0Vn')
        self.assertEqual(event.orig_thumb, payload['orig_thumb'])
        self.assertEqual(event.image_dhash, self.expected)

    def test_admin_put_recomputes_dhash_when_the_flyer_is_replaced(self):
        event = Event.objects.create(
            name='Wrap', shortcode='PUT1', poster=self.acct, is_event=True,
            orig_thumb='https://img.example/old.jpg',
            image_dhash=self.expected,
            start_date=timezone.now() + timedelta(days=2))
        with patch(FETCH, return_value=self.other_jpeg) as fetch:
            res = self._put(event.id, {
                'orig_thumb': 'https://img.example/new.jpg',
            })
        self.assertEqual(res.status_code, 200)
        fetch.assert_called_once_with('https://img.example/new.jpg')
        event.refresh_from_db()
        self.assertEqual(event.orig_thumb, 'https://img.example/new.jpg')
        self.assertEqual(event.image_dhash, self.other_expected)

    def test_admin_put_that_leaves_the_flyer_alone_does_not_refetch(self):
        event = Event.objects.create(
            name='Wrap', shortcode='PUT2', poster=self.acct, is_event=True,
            orig_thumb='https://img.example/same.jpg',
            image_dhash=self.expected,
            start_date=timezone.now() + timedelta(days=2))
        with patch(FETCH, return_value=self.other_jpeg) as fetch:
            res = self._put(event.id, {'name': 'Wrap again'})
        self.assertEqual(res.status_code, 200)
        fetch.assert_not_called()
        event.refresh_from_db()
        self.assertEqual(event.name, 'Wrap again')
        self.assertEqual(event.image_dhash, self.expected)

    def test_refresh_overwrite_recomputes_dhash_when_the_flyer_url_changes(self):
        with patch(FETCH, return_value=self.jpeg):
            obj, _ = self._upsert('WRAPREF__0__0', self._defaults())
        self.assertEqual(obj.image_dhash, self.expected)
        with patch(FETCH, return_value=self.other_jpeg) as fetch:
            obj, action = self._upsert(
                'WRAPREF__0__0',
                self._defaults(orig_thumb='https://img.example/wrap-v2.jpg'),
                overwrite=True)
        self.assertEqual(action, 'updated')
        fetch.assert_called_once_with('https://img.example/wrap-v2.jpg')
        obj.refresh_from_db()
        self.assertEqual(obj.orig_thumb, 'https://img.example/wrap-v2.jpg')
        self.assertEqual(obj.image_dhash, self.other_expected)

    def test_nightly_fill_empty_hashes_only_when_the_flyer_itself_is_filled(self):
        obj, _ = self._upsert(
            'WRAPFILL__0__0', self._defaults(orig_thumb=None))
        self.assertIsNone(obj.orig_thumb)
        self.assertIsNone(obj.image_dhash)
        with patch(FETCH, return_value=self.jpeg) as fetch:
            obj, _ = self._upsert('WRAPFILL__0__0', self._defaults())
        fetch.assert_called_once_with('https://img.example/wrap.jpg')
        obj.refresh_from_db()
        self.assertEqual(obj.image_dhash, self.expected)

    def test_nightly_rescrape_does_not_backfill_an_already_saved_empty_hash(self):
        # Rows created before hash-on-save stay the hasher's job. A later
        # nightly upsert that finds orig_thumb already filled must not
        # download the picture again.
        obj = Event.objects.create(
            name='Posada Outline Wrap 2026', shortcode='DgtKxLqnfdz',
            source_key='DgtKxLqnfdz__3__0', poster=self.acct, is_event=True,
            orig_thumb='https://img.example/DgtKxLqnfdz__3.jpg',
            image_dhash=None,
            start_date=timezone.now() + timedelta(days=1))
        with patch(FETCH, return_value=self.jpeg) as fetch:
            upsert_event(
                Event, 'DgtKxLqnfdz__3__0', 'DgtKxLqnfdz', 3,
                self._defaults(
                    orig_thumb='https://img.example/DgtKxLqnfdz__3.jpg'))
            fetch.assert_not_called()
        obj.refresh_from_db()
        self.assertIsNone(obj.image_dhash)

    def test_failed_download_leaves_the_row_unhashed_and_still_saves(self):
        with patch(FETCH, return_value=None):
            obj, action = self._upsert(
                'WRAPFAIL__0__0', self._defaults())
        self.assertEqual(action, 'created')
        obj.refresh_from_db()
        self.assertEqual(obj.orig_thumb, 'https://img.example/wrap.jpg')
        self.assertIsNone(obj.image_dhash)

    def test_undecodable_flyer_leaves_the_hash_empty(self):
        with patch(FETCH, return_value=b'not an image'):
            obj, _ = self._upsert('WRAPBAD__0__0', self._defaults())
        obj.refresh_from_db()
        self.assertIsNone(obj.image_dhash)

    def test_create_without_a_flyer_does_not_fetch(self):
        with patch(FETCH, return_value=self.jpeg) as fetch:
            obj, _ = self._upsert(
                'WRAPNONE__0__0', self._defaults(orig_thumb=None))
            fetch.assert_not_called()
        obj.refresh_from_db()
        self.assertIsNone(obj.image_dhash)

    def test_existing_hasher_still_fills_an_empty_upcoming_row(self):
        event = Event.objects.create(
            name='Backfill me', shortcode='HASHUP', poster=self.acct,
            is_event=True, orig_thumb='https://img.example/upcoming.jpg',
            image_dhash=None,
            start_date=timezone.now() + timedelta(days=4))
        out = StringIO()
        with patch(FETCH, return_value=self.jpeg):
            call_command('compute_image_hashes', stdout=out)
        event.refresh_from_db()
        self.assertEqual(event.image_dhash, self.expected)

    def test_existing_hasher_all_still_fills_an_empty_past_row(self):
        # Outline Wrap 103560 / 104113 start 12 Dec 2026; on 13 Dec the
        # default hasher skips them. --all is the past-row backfill.
        event = Event.objects.create(
            name='Posada Outline Wrap 2026', shortcode='DgtKxLqnfdz',
            poster=self.acct, is_event=True,
            orig_thumb='https://img.example/DgtKxLqnfdz__3.jpg',
            image_dhash=None,
            start_date=timezone.now() - timedelta(days=1))
        out = StringIO()
        with patch(FETCH, return_value=self.jpeg) as fetch:
            call_command('compute_image_hashes', stdout=out)
            fetch.assert_not_called()
        event.refresh_from_db()
        self.assertIsNone(event.image_dhash)
        with patch(FETCH, return_value=self.jpeg):
            call_command('compute_image_hashes', all=True, stdout=out)
        event.refresh_from_db()
        self.assertEqual(event.image_dhash, self.expected)

    def test_existing_hasher_does_not_overwrite_a_hash_saved_on_ingest(self):
        with patch(FETCH, return_value=self.jpeg):
            obj, _ = self._upsert('WRAPKEEP__0__0', self._defaults())
        self.assertEqual(obj.image_dhash, self.expected)
        with patch(FETCH, return_value=self.other_jpeg) as fetch:
            call_command('compute_image_hashes', stdout=StringIO())
            fetch.assert_not_called()
        obj.refresh_from_db()
        self.assertEqual(obj.image_dhash, self.expected)

    def test_duplicate_flyer_bars_are_unchanged(self):
        self.assertEqual(DHASH_MATCH_BITS, 6)
        self.assertEqual(DHASH_NEAR_BITS, 34)
