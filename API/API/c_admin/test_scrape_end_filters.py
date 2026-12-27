"""End-of-scrape re-check of ingest hide rules on rows already saved.

Filters in post_ingest run while a post is read. A row saved before a rule
existed stays public. The scrape finish path applies the same rules to
stored events. Captions are not stored, so the pass reads the public
Instagram page for a row that is still listed. Tests supply those captions
and never call Instagram, OpenAI, or Apify.

Run: python manage.py test c_admin.test_scrape_end_filters
"""
from datetime import datetime, timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from c_admin.models import Account
from event.fixture_dates import upcoming_local_day
from event.models import Event, Execution, Venue


def _aware(day):
    return timezone.make_aware(datetime(day.year, day.month, day.day))


# Public Instagram captions read on 2026-12-11 from the stored post URLs.
CAPTION_104253 = (
    "Katalyst gave Blue Note LA a holiday party with a pulse. "
    "Big sound, bigger energy. 🥂\n\n"
    "📸: @hirshowitzmusic\n\n"
    "#BlueNoteLA #Katalyst"
)
CAPTION_104254 = (
    "(Happy bday to) The legendary Brooklyn MC @yasiinbey closed out his "
    "three-night residency at @bluenotelosangeles, taking us on a musical "
    "journey through his extensive catalog while giving us a glimpse into "
    "his next creative chapter.\n\n"
    "Alongside the timeless classics that helped cement his place among "
    "hip-hop’s greatest MCs, Yasiin treated the audience to unreleased "
    "music from his forthcoming album produced by the incomparable "
    "@alanthechemist.\n\n"
    "What I’ve always appreciated about Yasiin is his commitment to the "
    "art form. His lyrical prowess, rhythmic delivery, and creative "
    "curiosity have allowed him to remain uniquely himself throughout the "
    "evolution of hip-hop.\n\n"
    "There’s something special about witnessing an artist with such a "
    "historically significant catalog who is still inspired to explore new "
    "creative territory. And with The Alchemist behind the production, I’m "
    "looking forward to hearing what these two masters of their respective "
    "crafts have created together.\n\n"
    "Three nights celebrating the legacy of one of hip-hop’s greatest "
    "voices, while reminding us that his story is still being written.\n\n"
    "📸 Images & Words by: Major Caldwell IV\n"
    "@way2majorarchive\n\n"
    "#TheKultureCapsule #DocumentingFutureHistory #leica #sigmalens #🔴📷"
)
CAPTION_MOBETTA = (
    "Dinner, drinks, and a holiday party that swings. "
    "Celebrate Christmas Eve at Blue Note LA with Mobetta "
    "and friends. Tickets available at the link in bio."
)


class ScrapeEndFilterTests(TestCase):
    def setUp(self):
        self.poster = Account.objects.create(
            user='bluenotelosangeles', forLocation='Los Angeles')
        self.venue = Venue.objects.create(
            name='Blue Note Jazz Club', city='Los Angeles', state='CA',
            country='USA')
        self.day = upcoming_local_day(2)
        self.client = APIClient()
        # Default: Instagram did not return a caption. Individual tests
        # replace this with the caption that page actually shows.
        self._use_caption(None)

    def _use_caption(self, caption):
        patcher = patch(
            'c_admin.scrape_end_filters.read_public_caption',
            return_value=caption)
        reader = patcher.start()
        self.addCleanup(patcher.stop)
        return reader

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

    def test_unreadable_caption_leaves_the_row_and_logs(self):
        row = self._event(
            name='Katalyst Holiday Party',
            artist='Katalyst',
            start_time=None,
            ticket_link=None,
            offering=None,
            orig_link='https://www.instagram.com/p/Dgy1UyhFNMR/',
            shortcode='Dgy1UyhFNMR')
        from c_admin.scrape_end_filters import apply_stored_ingest_filters
        with self.assertLogs('django', level='INFO') as logs:
            apply_stored_ingest_filters()
        row.refresh_from_db()
        self.assertTrue(row.is_event)
        self.assertTrue(any(
            'caption' in line and str(row.id) in line for line in logs.output))

    def test_104253_public_caption_hides_the_stored_recap(self):
        row = self._event(
            name='Katalyst Holiday Party',
            artist='Katalyst',
            start_time=None,
            ticket_link=None,
            link_in_bio=False,
            rsvp_required=False,
            orig_link='https://www.instagram.com/p/Dgy1UyhFNMR/',
            shortcode='Dgy1UyhFNMR')
        reader = self._use_caption(CAPTION_104253)
        from c_admin.scrape_end_filters import apply_stored_ingest_filters
        apply_stored_ingest_filters()
        reader.assert_called()
        row.refresh_from_db()
        self.assertFalse(row.is_event)
        self.assertNotIn(row.id, self._public_ids())

    def test_104254_public_caption_hides_the_stored_recap(self):
        row = self._event(
            name='Yasiin Bey Three-Night Residency',
            artist='Yasiin Bey',
            start_time=None,
            ticket_link=None,
            end_date=_aware(self.day + timedelta(days=2)),
            orig_link='https://www.instagram.com/p/Dgz7h92mIlL/',
            shortcode='Dgz7h92mIlL')
        self._use_caption(CAPTION_104254)
        from c_admin.scrape_end_filters import apply_stored_ingest_filters
        apply_stored_ingest_filters()
        row.refresh_from_db()
        self.assertFalse(row.is_event)

    def test_upcoming_listing_with_its_caption_stays(self):
        row = self._event(
            name='Mobetta Holiday Party with Maurice Mobetta Brown',
            artist='Maurice Mobetta Brown',
            start_time='7:00 PM',
            ticket_link='https://linktr.ee/BlueNoteLosAngeles',
            orig_link='https://www.instagram.com/p/MobettaEve/',
            shortcode='MobettaEve')
        self._use_caption(CAPTION_MOBETTA)
        from c_admin.scrape_end_filters import apply_stored_ingest_filters
        apply_stored_ingest_filters()
        row.refresh_from_db()
        self.assertTrue(row.is_event)
        self.assertIn(row.id, self._public_ids())

    def test_public_page_caption_is_taken_from_og_description(self):
        from c_admin.scrape_end_filters import caption_from_public_html
        html = (
            '<html><head>'
            '<meta property="og:description" content="12 likes, 1 comments - '
            'bluenotelosangeles on December 10, 2026: &quot;Katalyst gave '
            'Blue Note LA a holiday party with a pulse. Big sound, bigger '
            'energy. &#x1f942;\n\n&#x1f4f8;: &#064;hirshowitzmusic&quot;. " />'
            '</head></html>'
        )
        caption = caption_from_public_html(html)
        self.assertIn('Katalyst gave Blue Note LA a holiday party', caption)
        self.assertIn('📸', caption)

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

    def test_winter_series_recap_caption_hides_the_stored_lineup(self):
        # Run 580 / DhCBAQ7nsUY. The stored title is the past show's name
        # and the artists are filled. The public caption is what says the
        # night already happened.
        row = self._event(
            name='Thursday Winter Series with Visa',
            artist='Saburnia, Dj Merbear, The Aces',
            start_time=None,
            ticket_link=None,
            link_in_bio=False,
            rsvp_required=False,
            orig_link='https://www.instagram.com/p/DhCBAQ7nsUY/',
            shortcode='DhCBAQ7nsUY')
        self._use_caption(
            "Forever on replay. Thanks to everyone to sent it on a "
            "Thursday to our Winter series with Visa. An absolute dream "
            "lineup. Captured by: @benjamin.saprid")
        from c_admin.scrape_end_filters import apply_stored_ingest_filters
        apply_stored_ingest_filters()
        row.refresh_from_db()
        self.assertFalse(row.is_event)
        self.assertNotIn(row.id, self._public_ids())

    def test_throwback_thursdays_stored_series_stays(self):
        row = self._event(
            name='Throwback Thursdays',
            artist='DJ Nostalgia',
            start_time=None,
            ticket_link=None)
        from c_admin.scrape_end_filters import apply_stored_ingest_filters
        apply_stored_ingest_filters()
        row.refresh_from_db()
        self.assertTrue(row.is_event)

    def test_quiet_dated_night_without_recap_language_stays(self):
        row = self._event(
            name=None, artist=None, start_time=None)
        from c_admin.scrape_end_filters import apply_stored_ingest_filters
        apply_stored_ingest_filters()
        row.refresh_from_db()
        self.assertTrue(row.is_event)

    def test_run_scrape_applies_filters_after_the_scrape_returns(self):
        # The pass only reads rows from this execution (2026-12-13). A row
        # from another run stays listed.
        execution = Execution.objects.create(status='200')
        other = Execution.objects.create(status='200')
        recap = self._event(
            name='Weekend lookback', artist=None, start_time=None,
            exec=execution)
        bystander = self._event(
            name='Katalyst at Blue Note',
            artist='Katalyst',
            start_time='8:00 PM',
            exec=other)
        with patch(
                'c_admin.scraper.clean_download_images'), patch(
                'c_admin.scraper.get_headers', return_value={}), patch(
                'c_admin.management.commands.run_scrape.live_run_exists',
                return_value=False), patch.dict(
                'os.environ', {'OPENAI_API_KEY': 'sk-test-placeholder'}):
            from django.core.management import call_command
            call_command('run_scrape', exec_id=execution.id, verbosity=0)
        recap.refresh_from_db()
        bystander.refresh_from_db()
        self.assertFalse(recap.is_event)
        self.assertTrue(bystander.is_event)
