"""Second start time for two-showtime listings (owner 2026-12-20).

Event 105301 R&B Christmas Jamz prints 6pm & 9pm. Both are starts.
start_time stays one clock so list/grid parsers keep working. The later
start lives in second_start_time. end_time stays empty.
"""
from datetime import datetime

import jwt
from django.test import TestCase
from django.utils import timezone

from c_admin.models import Account
from c_auth.models import User
from event.models import Event, Execution, Venue


class SecondStartTimeStorageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(
            email='second-start@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': self.user.id}, 'secret', algorithm='HS256')
        Account.objects.create(
            user='slowjamz.co', is_personal=True, forLocation='Los Angeles')

    def test_model_has_nullable_second_start_time(self):
        field = Event._meta.get_field('second_start_time')
        self.assertTrue(field.null)
        self.assertEqual(field.max_length, 255)

    def test_public_event_returns_second_start_time(self):
        venue = Venue.objects.create(name='Slow Jamz Gallery')
        when = timezone.make_aware(datetime(2026, 12, 20, 0, 0))
        event = Event.objects.create(
            name='R&B Christmas Jamz',
            venue=venue,
            start_date=when,
            start_time='6:00 PM',
            second_start_time='9:00 PM',
            end_time=None,
            is_event=True,
            is_duplicate=False,
            forLocation='Los Angeles',
        )
        res = self.client.get('/v1/event/?id=%s' % event.id)
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body['start_time'], '6:00 PM')
        self.assertEqual(body['second_start_time'], '9:00 PM')
        self.assertIsNone(body['end_time'])

    def test_ingest_saves_second_start_time(self):
        payload = {
            'name': 'R&B Christmas Jamz',
            'isEvent': True,
            'is_duplicate': False,
            'poster': 'slowjamz.co',
            'shortcode': 'DhBsS5qmHTS',
            'sourceSlideIndex': 1,
            'sourceOrdinal': 0,
            'timestamp': '12-20-2026',
            'startDate': '12-20-2026',
            'startTime': '6:00 PM',
            'secondStartTime': '9:00 PM',
            'endTime': None,
            'venue': {'name': 'Slow Jamz Gallery'},
            'forLocation': 'Los Angeles',
        }
        res = self.client.post(
            '/v1/admin/event/',
            data={'events': [payload]},
            content_type='application/json',
            HTTP_AUTHORIZATION='Token ' + self.tok,
        )
        self.assertEqual(res.status_code, 200)
        event = Event.objects.get(shortcode='DhBsS5qmHTS')
        self.assertEqual(event.start_time, '6:00 PM')
        self.assertEqual(event.second_start_time, '9:00 PM')
        self.assertIsNone(event.end_time)

    def test_admin_put_can_set_second_start_time(self):
        venue = Venue.objects.create(name='Slow Jamz Gallery')
        event = Event.objects.create(
            exec=Execution.objects.create(),
            name='R&B Christmas Jamz',
            venue=venue,
            start_time='6:00 PM',
            is_event=True,
            is_duplicate=False,
        )
        res = self.client.put(
            '/v1/admin/event/',
            data={'id': event.id, 'event': {'second_start_time': '9:00 PM'}},
            content_type='application/json',
            HTTP_AUTHORIZATION='Token ' + self.tok,
        )
        self.assertEqual(res.status_code, 200)
        event.refresh_from_db()
        self.assertEqual(event.second_start_time, '9:00 PM')
        self.assertEqual(event.start_time, '6:00 PM')
