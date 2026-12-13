"""Permanent AccountDetail overrides for Offerings (LAF-252).

The ingest payload stores offerings on the JSON key `offering` (see
`to_api_payload`), even though the extractor field is `offerings`. Account
details must use that same key so fallback reads the extracted value
instead of always overwriting, which would make fallback behave like
enforce. Event.offering is the saved column.
"""
import jwt
from django.test import TestCase

from c_admin.extraction import to_api_payload
from c_admin.models import DETAIL_FIELD_CHOICES, Account, AccountDetail
from c_admin.test_extraction import mk_event
from c_auth.models import User
from event.models import Event


class DetailFieldChoicesTests(TestCase):
    def test_offerings_sits_next_to_genres(self):
        names = [name for name, _label in DETAIL_FIELD_CHOICES]
        self.assertIn('genres', names)
        self.assertIn('offering', names)
        self.assertEqual(names.index('offering'), names.index('genres') + 1)
        labels = dict(DETAIL_FIELD_CHOICES)
        self.assertEqual(labels['offering'], 'Offerings')

    def test_fields_endpoint_lists_offerings_next_to_genres(self):
        u = User.objects.create(email='details-fields@test.dev',
                                usertype='admin')
        tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')
        res = self.client.get(
            '/v1/admin/details/fields/',
            HTTP_AUTHORIZATION='Token ' + tok,
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        # list_detail_fields uses Success(data=fields) with the default
        # status=False, so the body is the list itself, not {data: ...}.
        fields = body if isinstance(body, list) else (body.get('data') or [])
        values = [f['value'] for f in fields]
        self.assertEqual(values[values.index('genres') + 1], 'offering')
        offering = next(f for f in fields if f['value'] == 'offering')
        self.assertEqual(offering['label'], 'Offerings')

    def test_admin_can_save_an_offering_detail(self):
        u = User.objects.create(email='details-save@test.dev',
                                usertype='admin')
        tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')
        acct = Account.objects.create(user='clubteegee', is_personal=True)
        res = self.client.post(
            '/v1/admin/details/',
            data={
                'account_id': acct.id,
                'field_name': 'offering',
                'value': 'Open Bar, Food',
                'mode': 'fallback',
            },
            content_type='application/json',
            HTTP_AUTHORIZATION='Token ' + tok,
        )
        self.assertEqual(res.status_code, 200)
        detail = AccountDetail.objects.get(account=acct, field_name='offering')
        self.assertEqual(detail.value, 'Open Bar, Food')
        self.assertEqual(detail.mode, 'fallback')


class IngestOfferingKeyTests(TestCase):
    def test_payload_uses_offering_not_offerings(self):
        ev = mk_event(offerings=['DJ Set', 'Open Bar'])
        payload = to_api_payload(
            ev, shortcode='abc', slide_index=0, ordinal=0,
            post_link='L', image_url='I', poster='clubteegee',
        )
        self.assertIn('offering', payload)
        self.assertNotIn('offerings', payload)
        self.assertEqual(payload['offering'], 'DJ Set, Open Bar')


class AdminEventOfferingOverrideTests(TestCase):
    def setUp(self):
        u = User.objects.create(email='offering-detail@test.dev',
                                usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')
        self.acct = Account.objects.create(
            user='clubteegee', is_personal=True)

    def _post(self, payload):
        return self.client.post(
            '/v1/admin/event/',
            data={'events': [payload]},
            content_type='application/json',
            HTTP_AUTHORIZATION='Token ' + self.tok,
        )

    def _base(self, shortcode, **extra):
        payload = {
            'name': 'Late Nite Tip',
            'isEvent': True,
            'is_duplicate': False,
            'poster': 'clubteegee',
            'shortcode': shortcode,
            'sourceSlideIndex': 0,
            'sourceOrdinal': 0,
            'timestamp': '12-12-2026',
            'startDate': '12-12-2026',
            'venue': {'name': 'Club Tee Gee'},
        }
        payload.update(extra)
        return payload

    def test_fallback_fills_empty_offering(self):
        AccountDetail.objects.create(
            account=self.acct, field_name='offering',
            value='Open Bar, Food', mode='fallback')
        res = self._post(self._base('DgOfferFb1', offering=None))
        self.assertEqual(res.status_code, 200)
        event = Event.objects.get(shortcode='DgOfferFb1')
        self.assertEqual(event.offering, 'Open Bar, Food')

    def test_fallback_keeps_extracted_offering(self):
        # Payload key is `offering`. If the override looked at `offerings`,
        # this extracted value would look empty and get overwritten.
        AccountDetail.objects.create(
            account=self.acct, field_name='offering',
            value='Open Bar, Food', mode='fallback')
        res = self._post(self._base('DgOfferFb2', offering='DJ Set'))
        self.assertEqual(res.status_code, 200)
        event = Event.objects.get(shortcode='DgOfferFb2')
        self.assertEqual(event.offering, 'DJ Set')

    def test_fallback_fills_blank_string_offering(self):
        AccountDetail.objects.create(
            account=self.acct, field_name='offering',
            value='Open Bar, Food', mode='fallback')
        res = self._post(self._base('DgOfferFb3', offering=''))
        self.assertEqual(res.status_code, 200)
        event = Event.objects.get(shortcode='DgOfferFb3')
        self.assertEqual(event.offering, 'Open Bar, Food')

    def test_enforce_overwrites_extracted_offering(self):
        # Existing saved Enforce rows must keep replacing the flyer value.
        # 2026-12-13: Add is a new mode; Enforce stays overwrite.
        AccountDetail.objects.create(
            account=self.acct, field_name='offering',
            value='Open Bar, Food', mode='enforce')
        res = self._post(self._base('DgOfferEn1', offering='DJ Set'))
        self.assertEqual(res.status_code, 200)
        event = Event.objects.get(shortcode='DgOfferEn1')
        self.assertEqual(event.offering, 'Open Bar, Food')

    def test_add_appends_offering_and_keeps_flyer_values(self):
        AccountDetail.objects.create(
            account=self.acct, field_name='offering',
            value='Open Bar, Food', mode='add')
        res = self._post(self._base('DgOfferAdd1', offering='DJ Set'))
        self.assertEqual(res.status_code, 200)
        event = Event.objects.get(shortcode='DgOfferAdd1')
        self.assertEqual(event.offering, 'DJ Set, Open Bar, Food')

    def test_add_skips_offering_already_on_the_flyer(self):
        AccountDetail.objects.create(
            account=self.acct, field_name='offering',
            value='Open Bar, Food', mode='add')
        res = self._post(self._base(
            'DgOfferAdd2', offering='DJ Set, Open Bar'))
        self.assertEqual(res.status_code, 200)
        event = Event.objects.get(shortcode='DgOfferAdd2')
        self.assertEqual(event.offering, 'DJ Set, Open Bar, Food')

    def test_add_does_not_duplicate_a_flyer_offering_case_insensitively(self):
        AccountDetail.objects.create(
            account=self.acct, field_name='offering',
            value='open bar', mode='add')
        res = self._post(self._base('DgOfferAdd3', offering='Open Bar'))
        self.assertEqual(res.status_code, 200)
        event = Event.objects.get(shortcode='DgOfferAdd3')
        self.assertEqual(event.offering, 'Open Bar')

    def test_add_fills_empty_offering_like_fallback(self):
        AccountDetail.objects.create(
            account=self.acct, field_name='offering',
            value='Open Bar, Food', mode='add')
        res = self._post(self._base('DgOfferAdd4', offering=None))
        self.assertEqual(res.status_code, 200)
        event = Event.objects.get(shortcode='DgOfferAdd4')
        self.assertEqual(event.offering, 'Open Bar, Food')

    def test_genres_enforce_still_overwrites(self):
        AccountDetail.objects.create(
            account=self.acct, field_name='genres',
            value='house', mode='enforce')
        res = self._post(self._base('DgGenreEn1', genres='techno'))
        self.assertEqual(res.status_code, 200)
        event = Event.objects.get(shortcode='DgGenreEn1')
        self.assertEqual(event.genres, 'house')

    def test_genres_add_appends_without_dropping_flyer_genres(self):
        AccountDetail.objects.create(
            account=self.acct, field_name='genres',
            value='house', mode='add')
        res = self._post(self._base('DgGenreAdd1', genres='techno'))
        self.assertEqual(res.status_code, 200)
        event = Event.objects.get(shortcode='DgGenreAdd1')
        self.assertEqual(event.genres, 'techno, house')

    def test_genres_fallback_still_keeps_extracted_genres(self):
        AccountDetail.objects.create(
            account=self.acct, field_name='genres',
            value='house', mode='fallback')
        res = self._post(self._base(
            'DgGenreFb1', genres='techno', offering='DJ Set'))
        self.assertEqual(res.status_code, 200)
        event = Event.objects.get(shortcode='DgGenreFb1')
        self.assertEqual(event.genres, 'techno')
        self.assertEqual(event.offering, 'DJ Set')

    def test_single_value_enforce_still_overwrites_artist(self):
        AccountDetail.objects.create(
            account=self.acct, field_name='artist',
            value='Resident DJ', mode='enforce')
        res = self._post(self._base('DgArtistEn1', artist='Guest DJ'))
        self.assertEqual(res.status_code, 200)
        event = Event.objects.get(shortcode='DgArtistEn1')
        self.assertEqual(event.artist, 'Resident DJ')


class AccountDetailAddModeApiTests(TestCase):
    def setUp(self):
        u = User.objects.create(email='details-add@test.dev',
                                usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')
        self.acct = Account.objects.create(user='clubteegee', is_personal=True)

    def test_admin_can_save_add_on_offering(self):
        res = self.client.post(
            '/v1/admin/details/',
            data={
                'account_id': self.acct.id,
                'field_name': 'offering',
                'value': 'Open Bar',
                'mode': 'add',
            },
            content_type='application/json',
            HTTP_AUTHORIZATION='Token ' + self.tok,
        )
        self.assertEqual(res.status_code, 200)
        detail = AccountDetail.objects.get(account=self.acct, field_name='offering')
        self.assertEqual(detail.mode, 'add')
        self.assertEqual(detail.value, 'Open Bar')

    def test_admin_can_save_add_on_genres(self):
        res = self.client.post(
            '/v1/admin/details/',
            data={
                'account_id': self.acct.id,
                'field_name': 'genres',
                'value': 'house',
                'mode': 'add',
            },
            content_type='application/json',
            HTTP_AUTHORIZATION='Token ' + self.tok,
        )
        self.assertEqual(res.status_code, 200)
        detail = AccountDetail.objects.get(account=self.acct, field_name='genres')
        self.assertEqual(detail.mode, 'add')

    def test_add_is_rejected_on_a_single_value_field(self):
        res = self.client.post(
            '/v1/admin/details/',
            data={
                'account_id': self.acct.id,
                'field_name': 'artist',
                'value': 'Resident DJ',
                'mode': 'add',
            },
            content_type='application/json',
            HTTP_AUTHORIZATION='Token ' + self.tok,
        )
        self.assertNotEqual(res.status_code, 200)
        self.assertFalse(
            AccountDetail.objects.filter(account=self.acct, field_name='artist').exists())

    def test_existing_enforce_row_can_still_be_updated_as_enforce(self):
        detail = AccountDetail.objects.create(
            account=self.acct, field_name='offering',
            value='Open Bar', mode='enforce')
        res = self.client.put(
            '/v1/admin/details/',
            data={'id': detail.id, 'value': 'Open Bar, Food', 'mode': 'enforce'},
            content_type='application/json',
            HTTP_AUTHORIZATION='Token ' + self.tok,
        )
        self.assertEqual(res.status_code, 200)
        detail.refresh_from_db()
        self.assertEqual(detail.mode, 'enforce')
        self.assertEqual(detail.value, 'Open Bar, Food')
