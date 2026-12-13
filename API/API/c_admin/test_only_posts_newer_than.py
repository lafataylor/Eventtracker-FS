"""Apify onlyPostsNewerThan: send LastRun, minus a safety margin.

A quiet nightly run used to ask instagram-post-scraper for each account's
newest resultsLimit posts, pay for them, then drop anything older than
LastRun inside process_post. These tests mock the Apify client and lock the
run_input:

- LastRun present: onlyPostsNewerThan is that marker minus the margin, as an
  ISO-8601 UTC string the actor's input schema accepts, and skipPinnedPosts
  is true so an old pin is not returned and billed. A pin newer than the
  cutoff is still kept.
- No LastRun (including the 4-week floor fetch_last_run invents for
  process_post): both fields are omitted, so a new account still gets its
  newest posts, pins included.
- APIFY_USE_NEWER_THAN off: both fields are omitted even when a marker exists.

resultsLimit stays the cap. The pasted-URL actor call is a single post the
owner named, not an account feed, so it must not grow a date filter.
"""
import os
import tempfile
from datetime import datetime, timedelta, timezone
from unittest import mock

import jwt
from django.test import TestCase, override_settings

from c_auth.models import User

from .models import LastRun
from .scraper import clean_scrape_using_apify, fetch_story_image_objects, scrape_using_apify


# The actor schema (apify/instagram-post-scraper and apify/instagram-scraper)
# accepts YYYY-MM-DD, optional THH:MM[:SS][.fraction][Z], or a relative
# period. A timezone offset other than Z is rejected.
APIFY_NEWER_THAN_PATTERN = (
    r'^(\d{4})-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])'
    r'(T[0-2]\d:[0-5]\d(:[0-5]\d)?(\.\d+)?Z?)?$'
)

# Whole seconds so the ISO string does not depend on float rounding.
MARKER = datetime(2026, 11, 27, 16, 0, 0, tzinfo=timezone.utc)


def cutoff(hours=1):
    return (MARKER - timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%M:%SZ')


class _RecordingActor:
    def __init__(self, dataset_id):
        self.dataset_id = dataset_id
        self.inputs = []

    def call(self, run_input=None, **kwargs):
        self.inputs.append(run_input)
        return {'id': 'run-1', 'defaultDatasetId': self.dataset_id}


class _EmptyDataset:
    def iterate_items(self):
        if False:
            yield None


class _RecordingClient:
    def __init__(self, token=None):
        self.token = token
        self.actors = {}

    def actor(self, name):
        if name not in self.actors:
            self.actors[name] = _RecordingActor(name)
        return self.actors[name]

    def dataset(self, dataset_id):
        return _EmptyDataset()


class NewerThanRunInputTests(TestCase):
    def setUp(self):
        # Pin the knobs. Individual tests override one of them.
        self._env = mock.patch.dict(os.environ, {
            'APIFY_API_KEY': 'test-key',
            'APIFY_USE_NEWER_THAN': 'true',
            'APIFY_NEWER_THAN_MARGIN_HOURS': '1',
        })
        self._env.start()
        self.addCleanup(self._env.stop)

    def marker_row(self, account, last_run=None):
        LastRun.objects.create(
            account=account,
            last_run=str(MARKER.timestamp()) if last_run is None else last_run,
        )

    def _output_path(self):
        handle = tempfile.NamedTemporaryFile(suffix='.json', delete=False)
        handle.close()
        self.addCleanup(lambda: os.path.exists(handle.name) and os.remove(handle.name))
        return handle.name

    def _client(self):
        client = _RecordingClient()
        patcher = mock.patch('c_admin.scraper.ApifyClient', return_value=client)
        patcher.start()
        self.addCleanup(patcher.stop)
        return client

    def _post_input(self, client, actor_name):
        actor = client.actors.get(actor_name)
        self.assertIsNotNone(actor, 'actor %s was not called' % actor_name)
        self.assertTrue(actor.inputs, 'actor %s was not called' % actor_name)
        return actor.inputs[-1]

    def _clean(self, account, enable_stories=False):
        client = self._client()
        ok = clean_scrape_using_apify(
            account, self._output_path(),
            enable_stories=enable_stories, enable_feed=True,
        )
        self.assertTrue(ok)
        return client

    def _legacy(self, account):
        client = self._client()
        ok = scrape_using_apify(
            account, 'out.json', self._output_path(),
            enable_stories=False, enable_feed=True,
        )
        self.assertTrue(ok)
        return client

    def test_nightly_sends_marker_minus_default_margin(self):
        self.marker_row('venue')
        client = self._clean('venue')
        run_input = self._post_input(client, 'apify/instagram-post-scraper')
        self.assertEqual(run_input['username'], ['venue'])
        self.assertEqual(run_input['resultsLimit'], 5)
        self.assertEqual(run_input['onlyPostsNewerThan'], '2026-11-27T15:00:00Z')
        self.assertEqual(run_input['onlyPostsNewerThan'], cutoff(1))
        self.assertRegex(run_input['onlyPostsNewerThan'], APIFY_NEWER_THAN_PATTERN)
        self.assertIs(run_input['skipPinnedPosts'], True)
        # The profile actor has no such fields; don't attach them there.
        profile = self._post_input(client, 'apify/instagram-profile-scraper')
        self.assertNotIn('onlyPostsNewerThan', profile)
        self.assertNotIn('skipPinnedPosts', profile)

    def test_nightly_omits_cutoff_when_the_account_has_no_last_run(self):
        # fetch_last_run still hands process_post a 4-week floor. That floor
        # is not a LastRun, so Apify must see the old request.
        client = self._clean('brand_new')
        run_input = self._post_input(client, 'apify/instagram-post-scraper')
        self.assertEqual(run_input, {'username': ['brand_new'], 'resultsLimit': 5})
        self.assertNotIn('onlyPostsNewerThan', run_input)
        self.assertNotIn('skipPinnedPosts', run_input)

    def test_nightly_omits_cutoff_when_last_run_is_blank(self):
        self.marker_row('blank', last_run='')
        client = self._clean('blank')
        run_input = self._post_input(client, 'apify/instagram-post-scraper')
        self.assertNotIn('onlyPostsNewerThan', run_input)
        self.assertNotIn('skipPinnedPosts', run_input)

    def test_nightly_omits_cutoff_when_the_switch_is_off(self):
        self.marker_row('venue')
        os.environ['APIFY_USE_NEWER_THAN'] = 'false'
        client = self._clean('venue')
        run_input = self._post_input(client, 'apify/instagram-post-scraper')
        self.assertEqual(run_input, {'username': ['venue'], 'resultsLimit': 5})
        self.assertNotIn('skipPinnedPosts', run_input)

    def test_env_margin_overrides_the_default_hour(self):
        self.marker_row('venue')
        os.environ['APIFY_NEWER_THAN_MARGIN_HOURS'] = '3'
        client = self._clean('venue')
        run_input = self._post_input(client, 'apify/instagram-post-scraper')
        self.assertEqual(run_input['onlyPostsNewerThan'], '2026-11-27T13:00:00Z')
        self.assertIs(run_input['skipPinnedPosts'], True)
        self.assertEqual(run_input['resultsLimit'], 5)

    @override_settings(APIFY_USE_NEWER_THAN='true', APIFY_NEWER_THAN_MARGIN_HOURS='2')
    def test_margin_and_switch_fall_back_to_settings_when_env_is_unset(self):
        self.marker_row('venue')
        os.environ.pop('APIFY_USE_NEWER_THAN', None)
        os.environ.pop('APIFY_NEWER_THAN_MARGIN_HOURS', None)
        client = self._clean('venue')
        run_input = self._post_input(client, 'apify/instagram-post-scraper')
        self.assertEqual(run_input['onlyPostsNewerThan'], '2026-11-27T14:00:00Z')
        self.assertIs(run_input['skipPinnedPosts'], True)

    def test_legacy_scrape_sends_marker_and_keeps_results_limit_8(self):
        self.marker_row('legacy')
        client = self._legacy('legacy')
        run_input = self._post_input(client, 'apify/instagram-post-scraper')
        self.assertEqual(run_input, {
            'username': ['legacy'],
            'resultsLimit': 8,
            'onlyPostsNewerThan': '2026-11-27T15:00:00Z',
            'skipPinnedPosts': True,
        })

    def test_legacy_scrape_omits_cutoff_without_a_last_run(self):
        client = self._legacy('legacy_new')
        run_input = self._post_input(client, 'apify/instagram-post-scraper')
        self.assertEqual(run_input, {'username': ['legacy_new'], 'resultsLimit': 8})

    def test_legacy_scrape_omits_cutoff_when_the_switch_is_off(self):
        self.marker_row('legacy')
        os.environ['APIFY_USE_NEWER_THAN'] = '0'
        client = self._legacy('legacy')
        run_input = self._post_input(client, 'apify/instagram-post-scraper')
        self.assertNotIn('onlyPostsNewerThan', run_input)
        self.assertNotIn('skipPinnedPosts', run_input)
        self.assertEqual(run_input['resultsLimit'], 8)

    def test_stories_actor_accepts_the_same_field_and_gets_it(self):
        # apify/instagram-scraper input schema includes onlyPostsNewerThan
        # next to resultsType=stories. Same marker, same margin. The
        # stories path also keeps resultsLimit from the 7-day floor PR.
        from c_admin.scraper import APIFY_REELS_RESULTS_LIMIT

        self.marker_row('stories_venue')
        client = _RecordingClient()
        fetch_story_image_objects(
            client, 'stories_venue', 'bio', 'https://example.com', MARKER.timestamp(),
        )
        run_input = self._post_input(client, 'apify/instagram-scraper')
        self.assertEqual(run_input['resultsType'], 'stories')
        self.assertEqual(
            run_input['directUrls'],
            ['https://www.instagram.com/stories_venue/'],
        )
        self.assertEqual(run_input['onlyPostsNewerThan'], '2026-11-27T15:00:00Z')
        self.assertIs(run_input['skipPinnedPosts'], True)
        self.assertEqual(run_input['resultsLimit'], APIFY_REELS_RESULTS_LIMIT)

    def test_stories_keep_seven_day_floor_when_there_is_no_last_run(self):
        # The caller still passes fetch_last_run's 4-week floor as last_fetched.
        # That value is for process_post and must not be forwarded. Stories
        # still send the 7-day floor + resultsLimit so Apify does not fetch
        # a deep reel history on a first scrape.
        from c_admin.scraper import APIFY_REELS_RESULTS_LIMIT

        floor = (MARKER - timedelta(weeks=4)).timestamp()
        client = _RecordingClient()
        fetch_story_image_objects(client, 'new_stories', '', '', floor)
        run_input = self._post_input(client, 'apify/instagram-scraper')
        self.assertEqual(run_input, {
            'resultsType': 'stories',
            'directUrls': ['https://www.instagram.com/new_stories/'],
            'onlyPostsNewerThan': '7 days',
            'resultsLimit': APIFY_REELS_RESULTS_LIMIT,
        })

    def test_stories_keep_seven_day_floor_when_the_switch_is_off(self):
        # Kill switch skips the LastRun tighten; the hard 7-day floor and
        # resultsLimit on stories/reels still apply (different concern).
        from c_admin.scraper import APIFY_REELS_RESULTS_LIMIT

        self.marker_row('stories_venue')
        os.environ['APIFY_USE_NEWER_THAN'] = 'off'
        client = _RecordingClient()
        fetch_story_image_objects(
            client, 'stories_venue', '', '', MARKER.timestamp(),
        )
        run_input = self._post_input(client, 'apify/instagram-scraper')
        self.assertEqual(run_input['onlyPostsNewerThan'], '7 days')
        self.assertEqual(run_input['resultsLimit'], APIFY_REELS_RESULTS_LIMIT)
        self.assertNotIn('skipPinnedPosts', run_input)
        self.assertEqual(run_input['resultsType'], 'stories')


class ExperimentalScrapeNewerThanTests(TestCase):
    def setUp(self):
        user = User.objects.create(email='newer-than@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': user.id}, 'secret', algorithm='HS256')
        self._env = mock.patch.dict(os.environ, {
            'APIFY_API_KEY': 'test-key',
            'APIFY_USE_NEWER_THAN': 'true',
            'APIFY_NEWER_THAN_MARGIN_HOURS': '1',
        })
        self._env.start()
        self.addCleanup(self._env.stop)

    def _post(self, username):
        client = _RecordingClient(token='test-key')
        with mock.patch('c_admin.views.ApifyClient', return_value=client):
            res = self.client.post(
                '/v1/admin/experimentalScrape/',
                data={'username': username},
                content_type='application/json',
                HTTP_AUTHORIZATION='Token ' + self.tok,
            )
        self.assertEqual(res.status_code, 200)
        actor = client.actors['apify/instagram-post-scraper']
        self.assertTrue(actor.inputs)
        return actor.inputs[-1]

    def test_experimental_scrape_sends_the_marker_when_the_account_has_one(self):
        LastRun.objects.create(account='some.promoter', last_run=str(MARKER.timestamp()))
        run_input = self._post('some.promoter')
        self.assertEqual(run_input, {
            'username': ['some.promoter'],
            'resultsLimit': 5,
            'onlyPostsNewerThan': '2026-11-27T15:00:00Z',
            'skipPinnedPosts': True,
        })

    def test_experimental_scrape_omits_cutoff_when_the_switch_is_off(self):
        LastRun.objects.create(account='some.promoter', last_run=str(MARKER.timestamp()))
        os.environ['APIFY_USE_NEWER_THAN'] = 'false'
        run_input = self._post('some.promoter')
        self.assertEqual(run_input, {
            'username': ['some.promoter'],
            'resultsLimit': 5,
        })
        self.assertNotIn('skipPinnedPosts', run_input)


class PastedPostUrlStaysUnfilteredTests(TestCase):
    """instagram-scraper accepts onlyPostsNewerThan, but this call is one URL."""

    def setUp(self):
        user = User.objects.create(email='paste-url@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': user.id}, 'secret', algorithm='HS256')

    def test_pasted_post_url_does_not_send_a_cutoff(self):
        LastRun.objects.create(account='some.promoter', last_run=str(MARKER.timestamp()))
        client = _RecordingClient(token='test-key')
        # The view re-imports ApifyClient inside the function, so the patch
        # has to land on the package, not on c_admin.views.
        with mock.patch.dict(os.environ, {
            'APIFY_API_KEY': 'test-key',
            'APIFY_USE_NEWER_THAN': 'true',
        }):
            with mock.patch('apify_client.ApifyClient', return_value=client):
                self.client.post(
                    '/v1/admin/createEventFromInstagram/',
                    data={'instagram_url': 'https://www.instagram.com/p/ABC123/'},
                    content_type='application/json',
                    HTTP_AUTHORIZATION='Token ' + self.tok,
                )
        self.assertIn('apify/instagram-scraper', client.actors)
        self.assertEqual(client.actors['apify/instagram-scraper'].inputs[-1], {
            'directUrls': ['https://www.instagram.com/p/ABC123/'],
            'resultsType': 'posts',
            'resultsLimit': 1,
        })
