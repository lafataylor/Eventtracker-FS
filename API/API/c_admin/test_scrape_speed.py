"""Nightly scrape speedups. Apify and OpenAI are fakes; nothing is billed.

Run: python manage.py test c_admin.test_scrape_speed
"""
import json
import os
import threading
import time
from datetime import date, datetime, timedelta, timezone as dt_tz
from io import StringIO
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from c_admin.instagram_handle import extract_innermost_handle, is_instagram_handle
from c_admin.models import Account, LastRun, Logs
from c_admin.scrape_run_stats import begin_run, db_write_lock, run_db_write, summary_line
from event.fixture_dates import upcoming_local_day
from event.models import BlacklistedLink, Event, Execution, Venue


RAW_NESTED = (
    "{'id': 339, 'user': \"{'id': 177, 'user': 'pegadospegados'}\"}"
)
OLD_TS = '2020-01-01T00:00:00.000Z'
NEW_TS = '2026-12-12T18:00:00.000Z'


def _env(**extra):
    base = {
        'APIFY_API_KEY': 'test-key',
        'APIFY_USE_NEWER_THAN': 'true',
        'APIFY_NEWER_THAN_MARGIN_HOURS': '1',
        'SCRAPE_CONCURRENCY': '1',
        'SLIDE_UPLOAD_WORKERS': '1',
        'EXTRACTION_WORKERS': '1',
        'DORMANT_TIERING': 'false',
    }
    base.update(extra)
    return base


class _Run(object):
    def __init__(self, client, run_id):
        self.client = client
        self.run_id = run_id

    def abort(self):
        self.client.aborted.append(self.run_id)


class _Dataset(object):
    def __init__(self, items):
        self._items = items

    def iterate_items(self):
        return iter(self._items)


class _Actor(object):
    def __init__(self, name, client):
        self.name = name
        self.client = client

    def call(self, run_input=None, **kwargs):
        self.client.calls.append((self.name, run_input, kwargs))
        items, run = self.client.respond(self.name, run_input)
        dataset_id = 'ds%s' % self.client.n
        self.client.n += 1
        if run is None:
            run = {
                'id': 'run-%s' % dataset_id,
                'defaultDatasetId': dataset_id,
                'status': 'SUCCEEDED',
            }
        else:
            run = dict(run)
            run.setdefault('defaultDatasetId', dataset_id)
            run.setdefault('id', 'run-%s' % dataset_id)
        self.client.datasets[run['defaultDatasetId']] = items or []
        return run


class _Client(object):
    def __init__(self, respond):
        self.respond = respond
        self.calls = []
        self.aborted = []
        self.datasets = {}
        self.n = 0

    def actor(self, name):
        return _Actor(name, self)

    def dataset(self, dataset_id):
        return _Dataset(self.datasets.get(dataset_id, []))

    def run(self, run_id):
        return _Run(self, run_id)


def _image(short, owner, timestamp=NEW_TS, **extra):
    item = {
        'type': 'Image',
        'shortCode': short,
        'timestamp': timestamp,
        'displayUrl': 'https://cdn.example/%s.jpg' % short,
        'caption': 'hello',
        'ownerUsername': owner,
    }
    item.update(extra)
    return item


def _profile(username, posts, biography='bio'):
    return {
        'username': username,
        'biography': biography,
        'externalUrl': 'https://example.com/%s' % username,
        'latestPosts': posts,
    }


class FastScrapeTests(TestCase):
    def setUp(self):
        self._seen = []

        def _process(item, account, biography, external, last_fetched, link_override=None):
            self._seen.append((account, item.get('shortCode'), biography))
            return []

        self._process_patch = mock.patch('c_admin.scraper.process_post', side_effect=_process)
        self._process_patch.start()
        self.addCleanup(self._process_patch.stop)

    def _run(self, accounts, respond, env=None, flags=None):
        from c_admin.scrape_speed import run_fast_scrape
        client = _Client(respond)
        processed = {name: set() for name in accounts}
        with mock.patch('c_admin.scrape_speed.ApifyClient', return_value=client), \
                mock.patch.dict(os.environ, _env(**(env or {})), clear=False):
            begin_run()
            run_fast_scrape(
                processed,
                flags or {name: (True, False) for name in accounts},
                exec_id=1,
                headers={},
                images_to_upload={'users': {}},
            )
        return client

    def _actors(self, client, name):
        return [call for call in client.calls if call[0] == name]

    def test_batches_usernames_and_splits_posts_by_owner(self):
        def respond(name, run_input):
            if name.endswith('profile-scraper'):
                return [], None
            posts = []
            for username in run_input['username']:
                posts.append(_image(username + '1', username))
            return posts, None

        client = self._run(
            ['alpha', 'bravo', 'charlie'],
            respond,
            env={'SCRAPE_PROFILE_FIRST': 'false', 'APIFY_BATCH_SIZE': '2'},
        )
        post_calls = self._actors(client, 'apify/instagram-post-scraper')
        self.assertEqual(len(post_calls), 2)
        grouped = [call[1]['username'] for call in post_calls]
        self.assertEqual(grouped, [['alpha', 'bravo'], ['charlie']])
        # Timeout is on by default (~300s) so a hung actor cannot run until afternoon.
        self.assertEqual(post_calls[0][2]['timeout_secs'], 300)
        self.assertEqual(post_calls[0][2]['wait_secs'], 300)
        by_account = {}
        for account, short, _bio in self._seen:
            by_account.setdefault(account, []).append(short)
        self.assertEqual(by_account['alpha'], ['alpha1'])
        self.assertEqual(by_account['bravo'], ['bravo1'])
        self.assertEqual(by_account['charlie'], ['charlie1'])

    def test_batch_uses_the_oldest_cutoff(self):
        older = datetime(2026, 11, 1, 12, 0, tzinfo=dt_tz.utc)
        newer = datetime(2026, 11, 20, 12, 0, tzinfo=dt_tz.utc)
        LastRun.objects.create(account='older', last_run=str(older.timestamp()))
        LastRun.objects.create(account='newer', last_run=str(newer.timestamp()))

        def respond(name, run_input):
            return [], None

        client = self._run(
            ['older', 'newer'],
            respond,
            env={'SCRAPE_PROFILE_FIRST': 'false', 'APIFY_BATCH_SIZE': '30'},
        )
        post = self._actors(client, 'apify/instagram-post-scraper')
        self.assertEqual(len(post), 1)
        # older LastRun minus the 1h margin, not the newer account's cutoff.
        self.assertEqual(post[0][1]['onlyPostsNewerThan'], '2026-11-01T11:00:00Z')
        self.assertTrue(post[0][1]['skipPinnedPosts'])

    def test_account_without_a_cutoff_does_not_widen_the_batch(self):
        marker = datetime(2026, 11, 20, 12, 0, tzinfo=dt_tz.utc)
        LastRun.objects.create(account='known', last_run=str(marker.timestamp()))

        def respond(name, run_input):
            return [], None

        client = self._run(
            ['known', 'brand_new'],
            respond,
            env={'SCRAPE_PROFILE_FIRST': 'false', 'APIFY_BATCH_SIZE': '30'},
        )
        post = self._actors(client, 'apify/instagram-post-scraper')
        self.assertEqual(len(post), 2)
        by_name = {tuple(call[1]['username']): call[1] for call in post}
        self.assertIn('onlyPostsNewerThan', by_name[('known',)])
        self.assertNotIn('onlyPostsNewerThan', by_name[('brand_new',)])

    def test_zero_timeout_omits_the_limits(self):
        def respond(name, run_input):
            return [], None

        client = self._run(
            ['alpha'],
            respond,
            env={
                'SCRAPE_PROFILE_FIRST': 'false',
                'APIFY_TIMEOUT_SECS': '0',
                'APIFY_WAIT_SECS': '0',
            },
        )
        _name, _payload, kwargs = self._actors(client, 'apify/instagram-post-scraper')[0]
        self.assertNotIn('timeout_secs', kwargs)
        self.assertNotIn('wait_secs', kwargs)

    def test_profile_first_skips_post_fetch_when_nothing_is_new(self):
        marker = datetime(2026, 12, 1, 0, 0, tzinfo=dt_tz.utc)
        LastRun.objects.create(account='quiet', last_run=str(marker.timestamp()))
        LastRun.objects.create(account='active', last_run=str(marker.timestamp()))

        def respond(name, run_input):
            if not name.endswith('profile-scraper'):
                posts = [_image('NEW1', username) for username in run_input['username']]
                return posts, None
            profiles = []
            for username in run_input['usernames']:
                if username == 'quiet':
                    posts = [_image('old_q', username, OLD_TS)]
                else:
                    # More than two new posts: not safe to trust latestPosts alone.
                    posts = [_image('n%s' % i, username, NEW_TS) for i in range(3)]
                profiles.append(_profile(username, posts))
            return profiles, None

        client = self._run(['quiet', 'active'], respond, env={'SCRAPE_PROFILE_FIRST': 'true'})
        self.assertEqual(len(self._actors(client, 'apify/instagram-profile-scraper')), 1)
        post = self._actors(client, 'apify/instagram-post-scraper')
        self.assertEqual(len(post), 1)
        self.assertEqual(post[0][1]['username'], ['active'])
        self.assertFalse(Logs.objects.filter(message__contains='No shortcode found').exists())
        self.assertTrue(Logs.objects.filter(message__contains='[NOTHING_NEW]').exists())

    def test_profile_latest_posts_used_when_one_or_two_are_complete(self):
        marker = datetime(2026, 12, 1, 0, 0, tzinfo=dt_tz.utc)
        LastRun.objects.create(account='solo', last_run=str(marker.timestamp()))

        def respond(name, run_input):
            self.assertTrue(name.endswith('profile-scraper'))
            return [_profile('solo', [_image('ONLY1', 'solo', NEW_TS)])], None

        client = self._run(['solo'], respond, env={'SCRAPE_PROFILE_FIRST': 'true'})
        self.assertEqual(self._actors(client, 'apify/instagram-post-scraper'), [])
        self.assertEqual(self._seen, [('solo', 'ONLY1', 'bio')])

    def test_incomplete_sidecar_falls_back_to_the_post_scraper(self):
        marker = datetime(2026, 12, 1, 0, 0, tzinfo=dt_tz.utc)
        LastRun.objects.create(account='solo', last_run=str(marker.timestamp()))
        sidecar = {
            'type': 'Sidecar',
            'shortCode': 'CAR1',
            'timestamp': NEW_TS,
            'ownerUsername': 'solo',
            'images': [],
        }

        def respond(name, run_input):
            if name.endswith('profile-scraper'):
                return [_profile('solo', [sidecar])], None
            return [_image('FROM_POST', 'solo', NEW_TS)], None

        client = self._run(['solo'], respond, env={'SCRAPE_PROFILE_FIRST': 'true'})
        self.assertEqual(len(self._actors(client, 'apify/instagram-post-scraper')), 1)
        self.assertIn('FROM_POST', [short for _a, short, _b in self._seen])

    def test_timeout_does_not_advance_last_run(self):
        marker = datetime(2026, 12, 1, 0, 0, tzinfo=dt_tz.utc)
        LastRun.objects.create(account='hung', last_run=str(marker.timestamp()))

        def respond(name, run_input):
            return [], {'id': 'hung-run', 'status': 'RUNNING'}

        client = self._run(
            ['hung'],
            respond,
            env={'SCRAPE_PROFILE_FIRST': 'false'},
        )
        self.assertEqual(client.aborted, ['hung-run'])
        self.assertEqual(
            LastRun.objects.get(account='hung').last_run,
            str(marker.timestamp()),
        )
        self.assertTrue(Logs.objects.filter(status='Failed', accounts_list__contains='hung').exists())

    def test_fresh_bio_cache_skips_the_profile_actor_when_profile_first_is_off(self):
        Account.objects.create(
            user='cached',
            profile_bio='stored bio',
            profile_external_url='https://example.com/cached',
            profile_cached_at=timezone.now() - timedelta(days=1),
        )
        Account.objects.create(user='newbie')

        def respond(name, run_input):
            if name.endswith('profile-scraper'):
                names = run_input['usernames']
                return [_profile(n, []) for n in names], None
            return [], None

        client = self._run(
            ['cached', 'newbie'],
            respond,
            env={'SCRAPE_PROFILE_FIRST': 'false', 'PROFILE_CACHE_DAYS': '7'},
        )
        profile_calls = self._actors(client, 'apify/instagram-profile-scraper')
        self.assertEqual(len(profile_calls), 1)
        self.assertEqual(profile_calls[0][1]['usernames'], ['newbie'])
        post_names = []
        for _name, payload, _kw in self._actors(client, 'apify/instagram-post-scraper'):
            post_names.extend(payload['username'])
        self.assertCountEqual(post_names, ['cached', 'newbie'])

    def test_cached_bio_is_not_overwritten_inside_the_window(self):
        Account.objects.create(
            user='cached',
            profile_bio='OLD BIO',
            profile_external_url='https://example.com/old',
            profile_cached_at=timezone.now() - timedelta(days=1),
        )
        marker = datetime(2026, 12, 1, 0, 0, tzinfo=dt_tz.utc)
        LastRun.objects.create(account='cached', last_run=str(marker.timestamp()))

        def respond(name, run_input):
            return [_profile(
                'cached',
                [_image('old', 'cached', OLD_TS)],
                biography='NEW BIO',
            )], None

        self._run(['cached'], respond, env={'SCRAPE_PROFILE_FIRST': 'true'})
        row = Account.objects.get(user='cached')
        self.assertEqual(row.profile_bio, 'OLD BIO')
        self.assertIsNotNone(row.latest_post_at)

    def test_malformed_username_is_not_sent_to_apify(self):
        def respond(name, run_input):
            return [], None

        client = self._run(
            ['real_handle', RAW_NESTED],
            respond,
            env={'SCRAPE_PROFILE_FIRST': 'false'},
        )
        names = []
        for _actor, payload, _kw in client.calls:
            names.extend(payload.get('username') or payload.get('usernames') or [])
        self.assertIn('real_handle', names)
        self.assertNotIn(RAW_NESTED, names)

    def test_dormant_accounts_rotate_across_nights(self):
        from c_admin.scrape_speed import dormant_due, dormant_slot
        quiet = 'quiet_club'
        slot = dormant_slot(quiet, 2)
        today = date(2026, 6, 1)
        while today.toordinal() % 2 == slot:
            today += timedelta(days=1)
        last = timezone.make_aware(datetime(today.year, today.month, today.day)) - timedelta(days=40)
        self.assertFalse(dormant_due(quiet, last, today, True, 21, 2))
        self.assertTrue(dormant_due(quiet, last, today + timedelta(days=1), True, 21, 2))
        # A recent post is checked every night.
        recent = timezone.make_aware(datetime(today.year, today.month, today.day)) - timedelta(days=2)
        self.assertTrue(dormant_due(quiet, recent, today, True, 21, 2))
        # No known post date is never skipped.
        self.assertTrue(dormant_due(quiet, None, today, True, 21, 2))
        slots = {dormant_slot('acct%s' % i, 2) for i in range(40)}
        self.assertEqual(slots, {0, 1})
        # Tiering off: always due.
        self.assertTrue(dormant_due(quiet, last, today, False, 21, 2))

        Account.objects.create(user=quiet, latest_post_at=last)
        Account.objects.create(
            user='busy_club',
            latest_post_at=timezone.now() - timedelta(days=1),
        )

        def respond(name, run_input):
            return [_profile(n, []) for n in run_input.get('usernames') or []], None

        with mock.patch('c_admin.scrape_speed.timezone.localdate', return_value=today):
            client = self._run(
                [quiet, 'busy_club'],
                respond,
                env={'DORMANT_TIERING': 'true', 'DORMANT_DAYS': '21', 'DORMANT_EVERY_N': '2'},
            )
        profile_names = []
        for _actor, payload, _kw in self._actors(client, 'apify/instagram-profile-scraper'):
            profile_names.extend(payload.get('usernames') or [])
        self.assertIn('busy_club', profile_names)
        self.assertNotIn(quiet, profile_names)


class WriteLockTests(TestCase):
    def test_lock_does_not_interleave(self):
        order = []

        def worker(n):
            with db_write_lock():
                order.append(('in', n))
                time.sleep(0.02)
                order.append(('out', n))

        threads = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(order), 8)
        for index in range(0, 8, 2):
            self.assertEqual(order[index][0], 'in')
            self.assertEqual(order[index + 1][0], 'out')
            self.assertEqual(order[index][1], order[index + 1][1])


class ConcurrentLogTests(TransactionTestCase):
    def test_threads_insert_logs_without_a_locked_error(self):
        errors = []

        def write(i):
            try:
                def _do():
                    Logs.objects.create(
                        scraped_at='t',
                        status='Step Progressed',
                        message='thread %s' % i,
                    )
                run_db_write(_do)
            except Exception as exc:
                errors.append(repr(exc))

        threads = [threading.Thread(target=write, args=(i,)) for i in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(
            Logs.objects.filter(status='Step Progressed').count(),
            6,
        )


class MediaRetryTests(TestCase):
    def test_default_is_two_attempts_and_a_short_wait(self):
        from c_admin.scraper import download_and_save_image
        calls = []

        def boom(url, timeout=None):
            calls.append(url)
            raise OSError('cdn down')

        with mock.patch('c_admin.media_fetch.media_get', side_effect=boom), \
                mock.patch('c_admin.scrape_speed.time.sleep') as slept, \
                mock.patch.dict(os.environ, _env(), clear=False):
            with self.assertRaises(OSError):
                download_and_save_image('https://cdn.example/a.jpg', '/tmp/nope.jpeg')
        self.assertEqual(len(calls), 2)
        slept.assert_called_once_with(2.0)


class ExtractionLimitTests(TestCase):
    def test_timeout_is_terminal_and_not_retried(self):
        from c_admin.extraction import ExtractionTerminalError, extract_events

        class Client(object):
            def __init__(self):
                self.calls = 0
                self.opts = None
                self.kwargs = None

            def with_options(self, **kwargs):
                self.opts = kwargs
                return self

            @property
            def beta(self):
                return self

            @property
            def chat(self):
                return self

            @property
            def completions(self):
                return self

            def parse(self, **kwargs):
                self.calls += 1
                self.kwargs = kwargs
                raise TimeoutError('Request timed out')

        client = Client()
        with mock.patch.dict(os.environ, _env(), clear=False):
            with self.assertRaises(ExtractionTerminalError) as caught:
                extract_events(client, ['http://img/0.jpg'], caption='c')
        self.assertEqual(caught.exception.kind, 'timeout')
        self.assertEqual(client.calls, 1)
        self.assertEqual(client.opts['max_retries'], 0)
        self.assertEqual(client.kwargs['max_tokens'], 4000)
        self.assertEqual(client.kwargs['timeout'], 60)

    def test_five_slide_chunks_use_the_4000_token_cap(self):
        from c_admin.extraction import SLIDE_BATCH_SIZE, extract_events
        from c_admin.test_extraction import mock_openai, mk_event
        from c_admin.extraction import PostExtraction

        self.assertEqual(SLIDE_BATCH_SIZE, 5)
        extraction = PostExtraction(post_type='single', events=[mk_event(event_name='X')])
        client = mock_openai(extraction)
        with mock.patch.dict(os.environ, _env(), clear=False):
            extract_events(client, ['http://img/%s.jpg' % i for i in range(6)])
        self.assertEqual(client.beta.chat.completions.parse.call_count, 2)
        for call in client.beta.chat.completions.parse.call_args_list:
            self.assertEqual(call.kwargs['max_tokens'], 4000)

    def test_length_limit_marks_the_post_handled_and_advances_last_run(self):
        from c_admin.extraction import ExtractionTerminalError
        from c_admin.scraper import clean_label_and_save_structured

        link = 'https://www.instagram.com/p/LENGTH1/'
        images = {
            'users': {
                'venue': {
                    'LENGTH1': {'path': '/tmp/missing.jpg', 'link': link},
                },
            },
        }
        with mock.patch.dict(os.environ, _env(), clear=False), \
                mock.patch('c_admin.scraper.saveImage', return_value='https://cdn.example/hosted.jpg'), \
                mock.patch(
                    'c_admin.extraction.extract_events',
                    side_effect=ExtractionTerminalError('length', 'cap'),
                ):
            saved = clean_label_and_save_structured(
                'venue', '1', '/tmp/no-such-context.json', images, {},
            )
        self.assertEqual(saved, 0)
        self.assertTrue(BlacklistedLink.objects.filter(url=link).exists())
        self.assertTrue(LastRun.objects.filter(account='venue').exists())

    def test_other_extraction_errors_do_not_advance_last_run(self):
        from c_admin.scraper import clean_label_and_save_structured

        link = 'https://www.instagram.com/p/DOWN1/'
        images = {
            'users': {
                'venue': {
                    'DOWN1': {'path': '/tmp/missing.jpg', 'link': link},
                },
            },
        }
        with mock.patch.dict(os.environ, _env(), clear=False), \
                mock.patch('c_admin.scraper.saveImage', return_value='https://cdn.example/hosted.jpg'), \
                mock.patch(
                    'c_admin.extraction.extract_events',
                    side_effect=RuntimeError('openai down'),
                ):
            saved = clean_label_and_save_structured(
                'venue', '1', '/tmp/no-such-context.json', images, {},
            )
        self.assertEqual(saved, 0)
        self.assertFalse(LastRun.objects.filter(account='venue').exists())
        self.assertFalse(BlacklistedLink.objects.filter(url=link).exists())


class EndFilterSpeedTests(TestCase):
    def setUp(self):
        self.poster = Account.objects.create(user='bluenote')
        self.venue = Venue.objects.create(name='Blue Note', city='Los Angeles')
        self.day = upcoming_local_day(3)

    def _event(self, **fields):
        defaults = dict(
            poster=self.poster,
            venue=self.venue,
            name='A night',
            artist='Someone',
            start_date=timezone.make_aware(datetime(self.day.year, self.day.month, self.day.day)),
            start_time='9:00 PM',
            is_event=True,
            orig_link='https://www.instagram.com/p/AAAA/',
        )
        defaults.update(fields)
        return Event.objects.create(**defaults)

    def test_stops_after_three_consecutive_429s(self):
        for i in range(5):
            self._event(orig_link='https://www.instagram.com/p/CODE%s/' % i, name='Night %s' % i)
        calls = []

        class Resp(object):
            status_code = 429
            url = 'https://www.instagram.com/p/x/'
            text = ''

        def fake_get(url, **kwargs):
            calls.append(url)
            return Resp()

        from c_admin.scrape_end_filters import apply_stored_ingest_filters
        with mock.patch('c_admin.scrape_end_filters.requests.get', side_effect=fake_get), \
                mock.patch.dict(os.environ, _env(), clear=False):
            apply_stored_ingest_filters()
        self.assertEqual(len(calls), 3)

    def test_a_success_resets_the_429_streak(self):
        for i in range(7):
            self._event(orig_link='https://www.instagram.com/p/MIX%s/' % i)
        calls = []

        class Resp(object):
            def __init__(self, code):
                self.status_code = code
                self.url = 'https://www.instagram.com/p/x/'
                self.text = '<html></html>'

            def raise_for_status(self):
                if self.status_code >= 400:
                    raise OSError('status %s' % self.status_code)

        pattern = [429, 429, 200, 429, 429, 429, 200]

        def fake_get(url, **kwargs):
            calls.append(url)
            return Resp(pattern[len(calls) - 1])

        from c_admin.scrape_end_filters import apply_stored_ingest_filters
        with mock.patch('c_admin.scrape_end_filters.requests.get', side_effect=fake_get), \
                mock.patch.dict(os.environ, _env(), clear=False):
            apply_stored_ingest_filters()
        # 429, 429, 200 resets, then 429, 429, 429 stops. The 7th page is not read.
        self.assertEqual(len(calls), 6)

    def test_current_run_only_leaves_other_executions_alone(self):
        this = Execution.objects.create(status='200')
        other = Execution.objects.create(status='200')
        mine = self._event(
            name='Weekend lookback', artist=None, start_time=None, exec=this,
            orig_link='https://www.instagram.com/p/MINE1/')
        theirs = self._event(
            name='Weekend lookback', artist=None, start_time=None, exec=other,
            orig_link='https://www.instagram.com/p/THEIRS/')
        from c_admin.scrape_end_filters import apply_stored_ingest_filters
        with mock.patch('c_admin.scrape_end_filters.read_public_caption', return_value=None):
            apply_stored_ingest_filters(exec_id=this.id)
        mine.refresh_from_db()
        theirs.refresh_from_db()
        self.assertFalse(mine.is_event)
        self.assertTrue(theirs.is_event)


class MalformedUsernameTests(TestCase):
    def test_extracts_the_innermost_handle(self):
        self.assertEqual(extract_innermost_handle(RAW_NESTED), 'pegadospegados')
        self.assertTrue(is_instagram_handle('pegadospegados'))
        self.assertTrue(is_instagram_handle('@pegadospegados'))
        self.assertFalse(is_instagram_handle(RAW_NESTED))
        self.assertFalse(is_instagram_handle('has space'))

    def test_a_non_handle_cannot_be_saved(self):
        with self.assertRaises(ValidationError):
            Account.objects.create(user=RAW_NESTED)
        row = Account.objects.create(user='ok_handle')
        Account.objects.filter(pk=row.pk).update(user=RAW_NESTED)
        row.refresh_from_db()
        row.status = 'Paused'
        row.save()
        row.refresh_from_db()
        self.assertEqual(row.status, 'Paused')
        row.user = 'still bad'
        with self.assertRaises(ValidationError):
            row.save()

    def test_command_dry_run_does_not_write_and_apply_renames(self):
        row = Account.objects.create(user='temp_name')
        Account.objects.filter(pk=row.pk).update(user=RAW_NESTED)
        buf = StringIO()
        call_command('fix_malformed_account_usernames', stdout=buf)
        row.refresh_from_db()
        self.assertEqual(row.user, RAW_NESTED)
        self.assertIn('dry-run', buf.getvalue())
        self.assertIn('pegadospegados', buf.getvalue())

        call_command('fix_malformed_account_usernames', '--apply', stdout=StringIO())
        row.refresh_from_db()
        self.assertEqual(row.user, 'pegadospegados')

    def test_command_apply_merges_into_the_existing_handle(self):
        bad = Account.objects.create(user='temp_bad')
        Account.objects.filter(pk=bad.pk).update(user=RAW_NESTED)
        good = Account.objects.create(user='pegadospegados', forLocation='Mexico City')
        event = Event.objects.create(poster=bad, name='Keep me', is_event=True)
        LastRun.objects.create(account=RAW_NESTED, last_run='10')
        LastRun.objects.create(account='pegadospegados', last_run='5')
        buf = StringIO()
        call_command('fix_malformed_account_usernames', stdout=buf)
        event.refresh_from_db()
        self.assertEqual(event.poster_id, bad.id)
        self.assertIn('MERGE', buf.getvalue())
        self.assertIn('dry-run', buf.getvalue())

        call_command('fix_malformed_account_usernames', '--apply', stdout=StringIO())
        event.refresh_from_db()
        bad.refresh_from_db()
        self.assertEqual(event.poster_id, good.id)
        self.assertEqual(bad.status, 'Retired')
        self.assertEqual(LastRun.objects.get(account='pegadospegados').last_run, '10')
        self.assertFalse(LastRun.objects.filter(account=RAW_NESTED).exists())


class SummaryLineTests(TestCase):
    def test_run_summary_is_one_greppable_json_line(self):
        from c_admin.scrape_run_stats import add_count, phase_begin, phase_end
        begin_run()
        add_count('accounts_checked', 4)
        add_count('apify_runs', 2)
        add_count('apify_timeouts', 1)
        phase_begin('profile')
        phase_end('profile')
        line = summary_line()
        self.assertTrue(line.startswith('[RUN_SUMMARY] '))
        payload = json.loads(line[len('[RUN_SUMMARY] '):])
        self.assertEqual(payload['accounts_checked'], 4)
        self.assertEqual(payload['apify_runs'], 2)
        self.assertEqual(payload['apify_timeouts'], 1)
        self.assertIn('profile', payload['phase_s'])
        self.assertIn('filters', payload['phase_s'])
