"""Favorites belong to the signed-in account.

2026-12-19: GET/add/remove used only an email the browser sent, and those
paths sat on the public allow-list. Anyone who knew an address could read
or change that person's hearts, and a leftover localStorage email painted
favorites after the site already treated the visitor as signed out.

The token names the user. A client-supplied email is ignored. No valid
login means the call fails.
"""
from datetime import datetime, time, timedelta

from django.test import TestCase
from django.utils import timezone

from c_auth.authentication import create_jwt_token
from c_auth.models import User
from event.fixture_dates import upcoming_local_day
from event.models import Event, FavoritesData, Venue


class FavoritesAuthTests(TestCase):
    def setUp(self):
        self.visitor = User.objects.create(
            email='fan@test.dev', usertype='regular'
        )
        self.other = User.objects.create(
            email='other@test.dev', usertype='regular'
        )
        jwt_token, _ = create_jwt_token(user_id=self.visitor.id, duration=60)
        self.auth = {'HTTP_AUTHORIZATION': 'Token ' + jwt_token}
        other_token, _ = create_jwt_token(user_id=self.other.id, duration=60)
        self.other_auth = {'HTTP_AUTHORIZATION': 'Token ' + other_token}

        day = upcoming_local_day(3)
        when = timezone.make_aware(datetime.combine(day, time(21, 0)))
        self.event = Event.objects.create(
            name='Night Show',
            shortcode='FAV1',
            start_date=when,
            start_time='09:00 PM',
            orig_link='https://www.instagram.com/p/FAV1/',
            orig_thumb='https://img/FAV1.jpg',
            is_event=True,
            is_duplicate=False,
            suppressed=False,
            timestamp=timezone.now(),
            venue=Venue.objects.create(name='FAV1', address='x'),
        )
        FavoritesData.objects.create(user_email=self.visitor.email).events.add(
            self.event
        )
        FavoritesData.objects.create(user_email=self.other.email)

    def _ids(self, res):
        self.assertEqual(res.status_code, 200, res.content[:300])
        return [row['id'] for row in res.json().get('favorites') or []]

    def test_get_without_a_token_fails_even_if_an_email_is_sent(self):
        res = self.client.get('/v1/event/favorites/', {'email': self.visitor.email})
        self.assertEqual(res.status_code, 403, res.content[:300])

    def test_add_and_remove_without_a_token_fail(self):
        add = self.client.post(
            '/v1/event/favorites/add/',
            {'email': self.visitor.email, 'event_ids': [self.event.id]},
            content_type='application/json',
        )
        self.assertEqual(add.status_code, 403, add.content[:300])
        remove = self.client.post(
            '/v1/event/favorites/remove/',
            {'email': self.visitor.email, 'event_ids': [self.event.id]},
            content_type='application/json',
        )
        self.assertEqual(remove.status_code, 403, remove.content[:300])

    def test_invalid_token_fails(self):
        res = self.client.get(
            '/v1/event/favorites/',
            HTTP_AUTHORIZATION='Token not-a-real-token',
        )
        self.assertEqual(res.status_code, 403, res.content[:300])

    def test_get_with_a_token_returns_that_users_favorites_without_an_email(self):
        res = self.client.get('/v1/event/favorites/', **self.auth)
        self.assertEqual(self._ids(res), [self.event.id])

    def test_get_ignores_a_different_email_the_browser_sends(self):
        res = self.client.get(
            '/v1/event/favorites/',
            {'email': self.other.email},
            **self.auth,
        )
        self.assertEqual(self._ids(res), [self.event.id])

    def test_add_uses_the_signed_in_email_not_the_one_in_the_body(self):
        extra = Event.objects.create(
            name='Afters',
            shortcode='FAV2',
            start_date=self.event.start_date,
            start_time='11:00 PM',
            orig_link='https://www.instagram.com/p/FAV2/',
            orig_thumb='https://img/FAV2.jpg',
            is_event=True,
            timestamp=timezone.now(),
            venue=Venue.objects.create(name='FAV2', address='y'),
        )
        res = self.client.post(
            '/v1/event/favorites/add/',
            {'email': self.other.email, 'event_ids': [extra.id]},
            content_type='application/json',
            **self.auth,
        )
        self.assertEqual(res.status_code, 200, res.content[:300])
        mine = FavoritesData.objects.get(user_email=self.visitor.email)
        theirs = FavoritesData.objects.get(user_email=self.other.email)
        self.assertIn(extra.id, list(mine.events.values_list('id', flat=True)))
        self.assertNotIn(extra.id, list(theirs.events.values_list('id', flat=True)))

    def test_remove_uses_the_signed_in_email_not_the_one_in_the_body(self):
        res = self.client.post(
            '/v1/event/favorites/remove/',
            {'email': self.other.email, 'event_ids': [self.event.id]},
            content_type='application/json',
            **self.auth,
        )
        self.assertEqual(res.status_code, 200, res.content[:300])
        mine = FavoritesData.objects.get(user_email=self.visitor.email)
        self.assertNotIn(
            self.event.id, list(mine.events.values_list('id', flat=True))
        )

    def test_one_account_cannot_read_another_accounts_favorites(self):
        res = self.client.get(
            '/v1/event/favorites/',
            {'email': self.visitor.email},
            **self.other_auth,
        )
        self.assertEqual(self._ids(res), [])


class FavoritesShareTests(TestCase):
    """Share links still name a person by email. 2026-12-19: after login
    became required, a signed-in viewer saw their own hearts under the
    other person's name, and a signed-out viewer saw an empty page.
    A signed-in caller may read that person's list. Unauthenticated
    callers still fail. Add and remove stay keyed to the login token.
    """

    def setUp(self):
        self.viewer = User.objects.create(
            email='sarah@test.dev', usertype='regular'
        )
        self.sharer = User.objects.create(
            email='dan@test.dev', usertype='regular'
        )
        jwt_token, _ = create_jwt_token(user_id=self.viewer.id, duration=60)
        self.auth = {'HTTP_AUTHORIZATION': 'Token ' + jwt_token}

        day = upcoming_local_day(3)
        when = timezone.make_aware(datetime.combine(day, time(21, 0)))
        self.viewer_event = Event.objects.create(
            name='Sarah Night',
            shortcode='SHR1',
            start_date=when,
            start_time='09:00 PM',
            orig_link='https://www.instagram.com/p/SHR1/',
            orig_thumb='https://img/SHR1.jpg',
            is_event=True,
            is_duplicate=False,
            suppressed=False,
            timestamp=timezone.now(),
            venue=Venue.objects.create(name='SHR1', address='x'),
        )
        self.sharer_event = Event.objects.create(
            name='Dan Night',
            shortcode='SHR2',
            start_date=when,
            start_time='10:00 PM',
            orig_link='https://www.instagram.com/p/SHR2/',
            orig_thumb='https://img/SHR2.jpg',
            is_event=True,
            is_duplicate=False,
            suppressed=False,
            timestamp=timezone.now(),
            venue=Venue.objects.create(name='SHR2', address='y'),
        )
        FavoritesData.objects.create(
            user_email=self.viewer.email
        ).events.add(self.viewer_event)
        FavoritesData.objects.create(
            user_email=self.sharer.email
        ).events.add(self.sharer_event)

    def _ids(self, res):
        self.assertEqual(res.status_code, 200, res.content[:300])
        return [row['id'] for row in res.json().get('favorites') or []]

    def test_shared_get_without_a_token_fails(self):
        res = self.client.get(
            '/v1/event/favorites/shared/',
            {'email': self.sharer.email},
        )
        self.assertEqual(res.status_code, 403, res.content[:300])

    def test_shared_get_with_a_token_returns_that_users_favorites(self):
        res = self.client.get(
            '/v1/event/favorites/shared/',
            {'email': self.sharer.email},
            **self.auth,
        )
        self.assertEqual(self._ids(res), [self.sharer_event.id])
        self.assertNotIn(self.viewer_event.id, self._ids(res))

    def test_shared_get_does_not_return_the_viewers_own_list(self):
        own = self.client.get('/v1/event/favorites/', **self.auth)
        self.assertEqual(self._ids(own), [self.viewer_event.id])
        shared = self.client.get(
            '/v1/event/favorites/shared/',
            {'email': self.sharer.email},
            **self.auth,
        )
        self.assertEqual(self._ids(shared), [self.sharer_event.id])

    def test_shared_get_without_an_email_fails(self):
        res = self.client.get('/v1/event/favorites/shared/', **self.auth)
        self.assertEqual(res.status_code, 400, res.content[:300])

    def test_shared_get_does_not_change_either_list(self):
        res = self.client.get(
            '/v1/event/favorites/shared/',
            {'email': self.sharer.email},
            **self.auth,
        )
        self.assertEqual(self._ids(res), [self.sharer_event.id])
        viewer = FavoritesData.objects.get(user_email=self.viewer.email)
        sharer = FavoritesData.objects.get(user_email=self.sharer.email)
        self.assertEqual(
            list(viewer.events.values_list('id', flat=True)),
            [self.viewer_event.id],
        )
        self.assertEqual(
            list(sharer.events.values_list('id', flat=True)),
            [self.sharer_event.id],
        )

    def test_add_and_remove_still_ignore_a_share_email(self):
        add = self.client.post(
            '/v1/event/favorites/add/',
            {'email': self.sharer.email, 'event_ids': [self.sharer_event.id]},
            content_type='application/json',
            **self.auth,
        )
        self.assertEqual(add.status_code, 200, add.content[:300])
        sharer = FavoritesData.objects.get(user_email=self.sharer.email)
        self.assertEqual(
            list(sharer.events.values_list('id', flat=True)),
            [self.sharer_event.id],
        )

        remove = self.client.post(
            '/v1/event/favorites/remove/',
            {'email': self.sharer.email, 'event_ids': [self.viewer_event.id]},
            content_type='application/json',
            **self.auth,
        )
        self.assertEqual(remove.status_code, 200, remove.content[:300])
        sharer = FavoritesData.objects.get(user_email=self.sharer.email)
        self.assertIn(
            self.sharer_event.id,
            list(sharer.events.values_list('id', flat=True)),
        )
