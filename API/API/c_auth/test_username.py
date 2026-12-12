"""Signed-in users can save a username on their own account.

The menu still shows first and last name. Username is a separate editable
field on Account and Settings. Existing accounts stay unnamed until the
owner of that account types one. Only the token's user can write it.
"""
from django.test import TestCase

from c_auth.authentication import create_jwt_token
from c_auth.models import User
from event.migration_safety import classify_source
from pathlib import Path


HERE = Path(__file__).resolve().parent


class UsernameApiTests(TestCase):
    def setUp(self):
        self.visitor = User.objects.create(
            email='visitor@example.com',
            usertype='regular',
            firstName='Ada',
            lastName='Visitor',
        )
        self.visitor.set_password('right')
        self.visitor.save()
        self.other = User.objects.create(
            email='other@example.com', usertype='regular'
        )
        jwt_token, _ = create_jwt_token(user_id=self.visitor.id, duration=60)
        self.auth = {'HTTP_AUTHORIZATION': 'Token ' + jwt_token}

    def test_login_and_me_return_null_username_when_unset(self):
        login = self.client.post(
            '/v1/auth/userLogin/',
            {'email': 'visitor@example.com', 'password': 'right'},
            content_type='application/json',
        )
        self.assertEqual(login.status_code, 200, login.content)
        self.assertIsNone(login.json()['user']['username'])
        me = self.client.get('/v1/auth/me/', **self.auth)
        self.assertEqual(me.status_code, 200, me.content)
        self.assertIsNone(me.json()['user']['username'])
        self.assertEqual(me.json()['user']['firstName'], 'Ada')

    def test_unsigned_put_is_rejected(self):
        res = self.client.put(
            '/v1/auth/username/',
            {'username': 'nightowl'},
            content_type='application/json',
        )
        self.assertEqual(res.status_code, 403)

    def test_can_save_and_clear_username_without_changing_the_display_name(self):
        res = self.client.put(
            '/v1/auth/username/',
            {'username': 'nightowl'},
            content_type='application/json',
            **self.auth,
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.visitor.refresh_from_db()
        self.assertEqual(self.visitor.username, 'nightowl')
        self.assertEqual(self.visitor.firstName, 'Ada')
        self.assertEqual(self.visitor.lastName, 'Visitor')

        res = self.client.put(
            '/v1/auth/username/',
            {'username': ''},
            content_type='application/json',
            **self.auth,
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.visitor.refresh_from_db()
        self.assertIn(self.visitor.username, (None, ''))

    def test_put_ignores_a_spoofed_user_id(self):
        res = self.client.put(
            '/v1/auth/username/',
            {'username': 'nightowl', 'user_id': self.other.id},
            content_type='application/json',
            **self.auth,
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.visitor.refresh_from_db()
        self.other.refresh_from_db()
        self.assertEqual(self.visitor.username, 'nightowl')
        self.assertIn(self.other.username, (None, ''))


class UsernameMigrationTests(TestCase):
    def test_username_migration_is_additive_auto_apply(self):
        path = HERE / 'migrations' / '0009_user_username.py'
        self.assertTrue(path.exists(), 'missing additive username migration')
        ok, reason = classify_source(path.read_text())
        self.assertTrue(ok, reason)
        self.assertEqual(reason, 'auto-apply')
