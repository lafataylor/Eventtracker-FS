"""Login stays renewable for about 30 days.

2026-12-19: the short login token stays short. The refresh token is what
lets a returning visitor stay signed in. Its lifetime is about 30 days.
"""
from datetime import datetime, timezone as dt_timezone, timedelta

import jwt
from django.test import TestCase

from c_auth.models import User


class RefreshTokenLifetimeTests(TestCase):
    def setUp(self):
        self.visitor = User.objects.create(
            email='visitor@example.com', usertype='regular'
        )
        self.visitor.set_password('right')
        self.visitor.save()

    def test_login_refresh_token_lasts_about_thirty_days(self):
        res = self.client.post(
            '/v1/auth/userLogin/',
            {'email': 'visitor@example.com', 'password': 'right'},
            content_type='application/json',
        )
        self.assertEqual(res.status_code, 200, res.content)
        refresh = res.json()['refreshToken']
        payload = jwt.decode(refresh, 'refresh-secret', algorithms=['HS256'])
        exp = datetime.fromtimestamp(payload['exp'], tz=dt_timezone.utc)
        remaining = exp - datetime.now(tz=dt_timezone.utc)
        self.assertGreater(remaining, timedelta(days=29))
        self.assertLess(remaining, timedelta(days=31))

    def test_refresh_issues_a_new_short_login_token(self):
        login = self.client.post(
            '/v1/auth/userLogin/',
            {'email': 'visitor@example.com', 'password': 'right'},
            content_type='application/json',
        )
        refresh = login.json()['refreshToken']
        res = self.client.post(
            '/v1/auth/refreshToken/',
            {'refreshToken': refresh},
            content_type='application/json',
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertTrue(res.json().get('jwtToken'))
        self.assertTrue(res.json().get('refreshToken'))
        new_refresh = jwt.decode(
            res.json()['refreshToken'], 'refresh-secret', algorithms=['HS256']
        )
        exp = datetime.fromtimestamp(new_refresh['exp'], tz=dt_timezone.utc)
        remaining = exp - datetime.now(tz=dt_timezone.utc)
        self.assertGreater(remaining, timedelta(days=29))
        self.assertLess(remaining, timedelta(days=31))
