"""End-of-scrape re-check of ingest hide rules on rows already saved.

Filters in post_ingest run while a post is read. A row saved before a rule
existed stays public. The scrape finish path must apply the same rules to
stored events, using only fields the row already has. Captions are not
stored, so a caption-only recap cannot be rechecked here.

Run: python manage.py test c_admin.test_scrape_end_filters
"""
from datetime import datetime, timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from c_admin.models import Account
from event.models import Event, Venue


def _aware(day):
    return timezone.make_aware(datetime(day.year, day.month, day.day))


class ScrapeEndFilterTests(TestCase):
    def setUp(self):
        self.poster = Account.objects.create(
            user='bluenotelosangeles', forLocation='Los Angeles')
        self.venue = Venue.objects.create(
            name='Blue Note Jazz Club', city='Los Angeles', state='CA',
            country='USA')
        self.day = timezone.localdate() + timedelta(days=2)
        self.client = APIClient()

    def _event(self, **fields):
        defaults = dict(
            poster=self.poster,
            venue=self.venue,
            name='Katalyst Holiday Party',
            artist='Katalyst',
            start_date=_aware(self.day),
            is_event=True,
            is_duplicate=False,
            suppressed=False,
            forLocation='Los Angeles',
        )
        defaults.update(fields)
        return Event.objects.create(**defaults)

    def _public_ids(self):
        response = self.client.get(
            '/v1/event/date/', {'date': self.day.isoformat()})
        self.assertEqual(response.status_code, 200)
        rows = response.json().get('data') or []
        return {row['id'] for row in rows}

    def test_stored_recap_row_is_hidden_and_upcoming_listing_stays(self):
        # Title carries the recap marker the live rule already matches.
        # No lineup and no clock: the hollow recap path hides it.
        recap = self._event(
            name='Weekend lookback', artist=None, start_time=None)
        upcoming = self._event(
            name='Katalyst at Blue Note',
            artist='Katalyst',
            start_time='8:00 PM',
            ticket_link='https://tickets.example/katalyst')

        from c_admin.scrape_end_filters import apply_stored_ingest_filters
        apply_stored_ingest_filters()

        recap.refresh_from_db()
        upcoming.refresh_from_db()
        self.assertFalse(recap.is_event)
        self.assertTrue(upcoming.is_event)

        public = self._public_ids()
        self.assertNotIn(recap.id, public)
        self.assertIn(upcoming.id, public)

    def test_photographer_recap_title_with_lineup_is_hidden(self):
        # Same photographer rule as ingest, applied to stored title text.
        row = self._event(
            name='Katalyst gave Blue Note LA a holiday party 📸',
            artist='Katalyst',
            start_time=None,
            ticket_link=None)
        from c_admin.scrape_end_filters import apply_stored_ingest_filters
        apply_stored_ingest_filters()
        row.refresh_from_db()
        self.assertFalse(row.is_event)

    def test_caption_only_photographer_recap_stays_when_title_is_plain(self):
        # 104253 / 104254 shape: the hide language lived in the caption,
        # which is not stored. Do not invent a caption to hide the row.
        row = self._event(
            name='Katalyst Holiday Party',
            artist='Katalyst',
            start_time=None,
            ticket_link=None,
            offering=None)
        from c_admin.scrape_end_filters import apply_stored_ingest_filters
        apply_stored_ingest_filters()
        row.refresh_from_db()
        self.assertTrue(row.is_event)

    def test_undated_and_sentinel_rows_are_hidden(self):
        undated = self._event(
            name='No date night', start_date=None, end_date=None)
        sentinel = self._event(
            name='Fallback date',
            start_date=_aware(datetime(2026, 1, 1).date()),
            end_date=None)
        from c_admin.scrape_end_filters import apply_stored_ingest_filters
        apply_stored_ingest_filters()
        undated.refresh_from_db()
        sentinel.refresh_from_db()
        self.assertFalse(undated.is_event)
        self.assertFalse(sentinel.is_event)

    def test_venue_vibe_title_without_lineup_or_clock_is_hidden(self):
        row = self._event(
            name='this is how our Saturdays are',
            artist=None,
            start_time=None)
        from c_admin.scrape_end_filters import apply_stored_ingest_filters
        apply_stored_ingest_filters()
        row.refresh_from_db()
        self.assertFalse(row.is_event)

    def test_quiet_dated_night_without_recap_language_stays(self):
        row = self._event(
            name=None, artist=None, start_time=None)
        from c_admin.scrape_end_filters import apply_stored_ingest_filters
        apply_stored_ingest_filters()
        row.refresh_from_db()
        self.assertTrue(row.is_event)

    def test_run_scrape_applies_filters_after_the_scrape_returns(self):
        recap = self._event(
            name='Weekend lookback', artist=None, start_time=None)
        with patch(
                'c_admin.scraper.clean_download_images'), patch(
                'c_admin.scraper.get_headers', return_value={}), patch(
                'c_admin.management.commands.run_scrape.live_run_exists',
                return_value=False), patch.dict(
                'os.environ', {'OPENAI_API_KEY': 'sk-test-placeholder'}):
            from django.core.management import call_command
            call_command('run_scrape', verbosity=0)
        recap.refresh_from_db()
        self.assertFalse(recap.is_event)
