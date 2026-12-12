"""Per-user default city (LAF-232).

A signed-in user can save one city the site already serves. Login returns
that choice so the site can open it. Unset stays null so today's landing
(Mexico City after login) is unchanged. Only the token's own user can
read or write the field.
"""
from django.test import TestCase

from c_auth.authentication import create_jwt_token
from c_auth.models import User
from event.migration_safety import classify_source
from pathlib import Path


HERE = Path(__file__).resolve().parent


class DefaultCityLoginTests(TestCase):
    def setUp(self):
        self.visitor = User.objects.create(
            email='visitor@example.com', usertype='regular'
        )
        self.visitor.set_password('right')
        self.visitor.save()

    def _login(self, email='visitor@example.com', password='right'):
        return self.client.post(
            '/v1/auth/userLogin/',
            {'email': email, 'password': password},
            content_type='application/json',
        )

    def test_login_returns_null_default_city_when_unset(self):
        res = self._login()
        self.assertEqual(res.status_code, 200, res.content)
        self.assertIsNone(res.json()['user']['defaultCity'])

    def test_login_returns_the_saved_default_city(self):
        self.visitor.defaultCity = 'losangeles'
        self.visitor.save()
        res = self._login()
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()['user']['defaultCity'], 'losangeles')


class DefaultCityApiTests(TestCase):
    def setUp(self):
        self.visitor = User.objects.create(
            email='visitor@example.com', usertype='regular'
        )
        self.visitor.set_password('right')
        self.visitor.save()
        self.other = User.objects.create(
            email='other@example.com', usertype='regular'
        )
        self.other.set_password('right')
        self.other.save()
        jwt_token, _ = create_jwt_token(user_id=self.visitor.id, duration=60)
        self.auth = {'HTTP_AUTHORIZATION': 'Token ' + jwt_token}

    def _put(self, city, extra=None, headers=None):
        body = {'city': city}
        if extra:
            body.update(extra)
        return self.client.put(
            '/v1/auth/defaultCity/',
            body,
            content_type='application/json',
            **(headers if headers is not None else self.auth),
        )

    def test_unsigned_get_and_put_are_rejected(self):
        get_res = self.client.get('/v1/auth/me/')
        self.assertEqual(get_res.status_code, 403)
        put_res = self.client.put(
            '/v1/auth/defaultCity/',
            {'city': 'Berlin'},
            content_type='application/json',
        )
        self.assertEqual(put_res.status_code, 403)

    def test_me_returns_the_signed_in_user_and_default_city(self):
        self.visitor.defaultCity = 'berlin'
        self.visitor.save()
        res = self.client.get('/v1/auth/me/', **self.auth)
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertEqual(str(body['user']['id']), str(self.visitor.id))
        self.assertEqual(body['user']['email'], 'visitor@example.com')
        self.assertEqual(body['user']['defaultCity'], 'berlin')

    def test_can_set_a_served_city_by_name_or_slug(self):
        res = self._put('Los Angeles')
        self.assertEqual(res.status_code, 200, res.content)
        self.visitor.refresh_from_db()
        self.assertEqual(self.visitor.defaultCity, 'losangeles')

        res = self._put('berlin')
        self.assertEqual(res.status_code, 200, res.content)
        self.visitor.refresh_from_db()
        self.assertEqual(self.visitor.defaultCity, 'berlin')

    def test_unknown_city_is_rejected_and_does_not_change_the_saved_one(self):
        self.visitor.defaultCity = 'mexicocity'
        self.visitor.save()
        res = self._put('Paris')
        self.assertEqual(res.status_code, 400, res.content)
        self.visitor.refresh_from_db()
        self.assertEqual(self.visitor.defaultCity, 'mexicocity')

    def test_can_clear_the_default_city(self):
        self.visitor.defaultCity = 'bali'
        self.visitor.save()
        res = self._put(None)
        self.assertEqual(res.status_code, 200, res.content)
        self.visitor.refresh_from_db()
        self.assertIn(self.visitor.defaultCity, (None, ''))

    def test_put_ignores_a_spoofed_user_id_and_only_updates_the_token_user(self):
        res = self._put('Bali', extra={'user_id': self.other.id})
        self.assertEqual(res.status_code, 200, res.content)
        self.visitor.refresh_from_db()
        self.other.refresh_from_db()
        self.assertEqual(self.visitor.defaultCity, 'bali')
        self.assertIn(self.other.defaultCity, (None, ''))


class DefaultCityMigrationTests(TestCase):
    def test_default_city_migration_is_additive_auto_apply(self):
        path = HERE / 'migrations' / '0008_user_defaultcity.py'
        self.assertTrue(path.exists(), 'missing additive defaultCity migration')
        ok, reason = classify_source(path.read_text())
        self.assertTrue(ok, reason)
        self.assertEqual(reason, 'auto-apply')
