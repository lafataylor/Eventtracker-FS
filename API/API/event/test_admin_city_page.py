"""Admin Manage Events city summary + paginated inbox (LAF-124).

Owner 2026-12-01: replace the accordion (which still downloaded the full
inbox) with a city dropdown. First request is city names + counts only;
events load in batches of 25 for the selected city, with search / filter /
sort applied server-side across that city's full inbox (including rows not
yet scrolled into view).
"""
from datetime import datetime, time, timedelta

import jwt
from django.test import TestCase
from django.utils import timezone

from c_admin.models import Account
from c_auth.models import User
from .models import Event, Venue


class AdminCityPageTests(TestCase):
    def setUp(self):
        u = User.objects.create(email='citypage@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')
        self.today = timezone.localdate()
        self.la = Account.objects.create(user='la_poster', forLocation='Los Angeles')
        self.berlin = Account.objects.create(user='ber_poster', forLocation='Berlin')
        self.venue = Venue.objects.create(name='Room', city='Somewhere', address='1')

    def _auth(self):
        return {'HTTP_AUTHORIZATION': 'Token ' + self.tok}

    def _local(self, day, hour=21):
        return timezone.make_aware(datetime.combine(day, time(hour, 0)))

    def _ev(self, name, days, **kw):
        day = self.today + timedelta(days=days)
        base = dict(
            name=name,
            start_date=self._local(day),
            start_time='09:00 PM',
            is_event=True,
            is_duplicate=False,
            suppressed=False,
            timestamp=timezone.now(),
            created_at=timezone.now(),
            shortcode='P%s' % name.replace(' ', ''),
            orig_link='https://www.instagram.com/p/P%s/' % name.replace(' ', ''),
            venue=self.venue,
            poster=self.la,
            forLocation='Los Angeles',
        )
        base.update(kw)
        return Event.objects.create(**base)

    def test_summary_returns_city_names_and_counts_without_events(self):
        self._ev('LA one', 1, forLocation='Los Angeles', poster=self.la)
        self._ev('LA two', 2, forLocation='Los Angeles', poster=self.la)
        self._ev('Berlin night', 1, forLocation='Berlin', poster=self.berlin)
        # Series collapses to one card — counts must use collapsed cards.
        self._ev('weekly', 1, shortcode='W', orig_link='https://www.instagram.com/p/W/',
                 forLocation='Los Angeles', poster=self.la)
        self._ev('weekly', 8, shortcode='W', orig_link='https://www.instagram.com/p/W/',
                 forLocation='Los Angeles', poster=self.la)

        res = self.client.get('/v1/admin/event/', {'summary': 'cities'}, **self._auth())
        self.assertEqual(res.status_code, 200)
        body = res.json()['data']
        self.assertNotIn('events', body)
        cities = {row['city']: row['count'] for row in body['cities']}
        self.assertEqual(cities['all'], 4)  # 2 LA singles + Berlin + 1 series
        self.assertEqual(cities['Los Angeles'], 3)
        self.assertEqual(cities['Berlin'], 1)
        self.assertEqual(cities['Mexico City'], 0)
        self.assertEqual(cities['Bali'], 0)
        labels = [row['label'] for row in body['cities']]
        self.assertEqual(labels[0], 'All cities')
        self.assertEqual(
            [row['city'] for row in body['cities']],
            ['all', 'Los Angeles', 'Mexico City', 'Berlin', 'Bali'],
        )

    def test_paginated_city_batch_of_25_with_has_more(self):
        for i in range(30):
            self._ev('LA %02d' % i, 1 + (i % 10),
                     forLocation='Los Angeles', poster=self.la,
                     shortcode='LA%d' % i,
                     orig_link='https://www.instagram.com/p/LA%d/' % i)
        self._ev('Berlin only', 1, forLocation='Berlin', poster=self.berlin,
                 shortcode='BER1', orig_link='https://www.instagram.com/p/BER1/')

        res = self.client.get(
            '/v1/admin/event/',
            {'city': 'Los Angeles', 'limit': 25, 'offset': 0, 'sort': 'start_date_asc'},
            **self._auth(),
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()['data']
        self.assertEqual(body['total'], 30)
        self.assertEqual(body['limit'], 25)
        self.assertEqual(body['offset'], 0)
        self.assertTrue(body['has_more'])
        self.assertEqual(len(body['events']), 25)
        # City scoping: no Berlin row in the LA page.
        self.assertTrue(all(
            'Berlin' not in (e.get('forLocation') or '')
            for e in body['events']
        ))

        res2 = self.client.get(
            '/v1/admin/event/',
            {'city': 'Los Angeles', 'limit': 25, 'offset': 25, 'sort': 'start_date_asc'},
            **self._auth(),
        )
        body2 = res2.json()['data']
        self.assertEqual(len(body2['events']), 5)
        self.assertFalse(body2['has_more'])

    def test_all_cities_paginates_across_full_inbox(self):
        self._ev('LA', 1, forLocation='Los Angeles', poster=self.la)
        self._ev('Berlin', 2, forLocation='Berlin', poster=self.berlin)
        res = self.client.get(
            '/v1/admin/event/',
            {'city': 'all', 'limit': 25, 'offset': 0},
            **self._auth(),
        )
        body = res.json()['data']
        self.assertEqual(body['total'], 2)
        names = {e['name'] for e in body['events']}
        self.assertEqual(names, {'LA', 'Berlin'})

    def test_search_and_account_filter_are_server_side_for_selected_city(self):
        self._ev('Leafblower Show', 1, forLocation='Los Angeles', poster=self.la,
                 shortcode='LB1', orig_link='https://www.instagram.com/p/LB1/')
        self._ev('Other Gig', 1, forLocation='Los Angeles', poster=self.la,
                 shortcode='OG1', orig_link='https://www.instagram.com/p/OG1/')
        other = Account.objects.create(user='other_acct', forLocation='Los Angeles')
        self._ev('Leafblower Elsewhere', 1, forLocation='Los Angeles', poster=other,
                 shortcode='LB2', orig_link='https://www.instagram.com/p/LB2/')
        # Berlin match must not leak into LA search.
        self._ev('Leafblower Berlin', 1, forLocation='Berlin', poster=self.berlin,
                 shortcode='LBB', orig_link='https://www.instagram.com/p/LBB/')

        res = self.client.get(
            '/v1/admin/event/',
            {
                'city': 'Los Angeles',
                'limit': 25,
                'offset': 0,
                'q': 'Leafblower',
                'account': 'la_poster',
            },
            **self._auth(),
        )
        body = res.json()['data']
        self.assertEqual(body['total'], 1)
        self.assertEqual(body['events'][0]['name'], 'Leafblower Show')

    def test_sort_name_desc_orders_selected_city(self):
        self._ev('Alpha', 1, forLocation='Los Angeles', poster=self.la,
                 shortcode='A1', orig_link='https://www.instagram.com/p/A1/')
        self._ev('Zulu', 1, forLocation='Los Angeles', poster=self.la,
                 shortcode='Z1', orig_link='https://www.instagram.com/p/Z1/')
        res = self.client.get(
            '/v1/admin/event/',
            {'city': 'Los Angeles', 'limit': 25, 'offset': 0, 'sort': 'name_desc'},
            **self._auth(),
        )
        names = [e['name'] for e in res.json()['data']['events']]
        self.assertEqual(names, ['Zulu', 'Alpha'])

    def test_legacy_get_without_page_params_still_returns_full_list(self):
        # Backward compatibility for any caller that still expects the old shape.
        self._ev('legacy', 1)
        res = self.client.get('/v1/admin/event/', **self._auth())
        self.assertEqual(res.status_code, 200)
        data = res.json()['data']
        self.assertIsInstance(data, list)
        self.assertEqual(data[0]['name'], 'legacy')
