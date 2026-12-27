"""SQLite write-lock behaviour under the nightly scrape's concurrent saves.

The scrape process writes Logs / LastRun through Django ORM while four
account workers POST event batches to gunicorn. Both processes share one
SQLite file. 2026-12-17/18: "database is locked" and
`Event creation response: {'status': 'failure', 'message': 'Server
Processing Error   '}` with SCRAPE_CONCURRENCY=4.

A deferred BEGIN (Django's SQLite default) takes a SHARED lock on the
first SELECT. Upgrading that to a write while another connection is
writing returns SQLITE_BUSY immediately — the busy handler is skipped
to avoid deadlock. busy_timeout=5000 never runs. get_or_create inside
AdminEvent.post is exactly that read-then-write.

These tests use TransactionTestCase so worker threads are not hidden
inside TestCase's open transaction.
"""
import gc
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import jwt
from django.db import OperationalError, close_old_connections, connection, transaction
from django.db.backends.sqlite3.base import DatabaseWrapper
from django.test import TransactionTestCase

from c_admin.models import Account, Logs
from c_auth.models import User
from event.ingest import upsert_event
from event.models import Event
from event.sqlite_concurrency import (
    BUSY_TIMEOUT_MS,
    configure_sqlite_connection,
    install_sqlite_concurrency,
    is_locked_error,
    retry_if_locked,
)


class SqlitePragmaTests(TransactionTestCase):
    def test_django_connection_waits_on_a_busy_writer(self):
        connection.ensure_connection()
        with connection.cursor() as cursor:
            cursor.execute('PRAGMA busy_timeout')
            timeout_ms = cursor.fetchone()[0]
        self.assertGreaterEqual(timeout_ms, BUSY_TIMEOUT_MS)

    def test_file_database_uses_wal(self):
        path = Path(tempfile.mkdtemp()) / 'wal-check.sqlite3'
        import sqlite3
        raw = sqlite3.connect(str(path))
        try:
            configure_sqlite_connection(raw, name=str(path))
            mode = raw.execute('PRAGMA journal_mode').fetchone()[0]
            timeout_ms = raw.execute('PRAGMA busy_timeout').fetchone()[0]
        finally:
            raw.close()
        self.assertEqual(mode.lower(), 'wal')
        self.assertGreaterEqual(timeout_ms, BUSY_TIMEOUT_MS)

    def test_memory_database_does_not_force_wal(self):
        import sqlite3
        raw = sqlite3.connect(':memory:')
        try:
            configure_sqlite_connection(raw, name=':memory:')
            mode = raw.execute('PRAGMA journal_mode').fetchone()[0]
        finally:
            raw.close()
        self.assertNotEqual(mode.lower(), 'wal')

    def test_django_file_connection_uses_wal_after_gc(self):
        """connection_created must still fire after install returns.

        PR #250 connected a nested `_on_connect` with Django's default
        weak=True. Nothing held the receiver, so gc.collect() dropped it
        and live file DBs stayed in journal_mode=delete. Production
        2026-12-27 (`65eba74`): connection_created had 0 live receivers.
        """
        install_sqlite_concurrency()
        gc.collect()
        path = Path(tempfile.mkdtemp()) / 'wal-signal.sqlite3'
        wrapper = DatabaseWrapper({
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': str(path),
            'OPTIONS': {'timeout': 20},
            'TIME_ZONE': None,
            'CONN_MAX_AGE': 0,
            'CONN_HEALTH_CHECKS': False,
            'AUTOCOMMIT': True,
            'ATOMIC_REQUESTS': False,
        }, alias='wal_signal_check')
        try:
            wrapper.ensure_connection()
            with wrapper.cursor() as cursor:
                cursor.execute('PRAGMA journal_mode')
                mode = cursor.fetchone()[0]
                cursor.execute('PRAGMA synchronous')
                synchronous = cursor.fetchone()[0]
                cursor.execute('PRAGMA busy_timeout')
                timeout_ms = cursor.fetchone()[0]
        finally:
            wrapper.close()
        self.assertEqual(str(mode).lower(), 'wal')
        self.assertEqual(synchronous, 1)
        self.assertEqual(timeout_ms, 20000)


class LockedRetryTests(TransactionTestCase):
    def test_locked_error_is_recognised(self):
        self.assertTrue(is_locked_error(OperationalError('database is locked')))
        self.assertTrue(is_locked_error(OperationalError('database is busy')))
        self.assertFalse(is_locked_error(OperationalError('no such table: event')))

    def test_retry_if_locked_succeeds_after_transient_lock(self):
        calls = {'n': 0}

        def flaky():
            calls['n'] += 1
            if calls['n'] < 3:
                raise OperationalError('database is locked')
            return 'saved'

        self.assertEqual(retry_if_locked(flaky), 'saved')
        self.assertEqual(calls['n'], 3)

    def test_retry_if_locked_does_not_swallow_other_errors(self):
        def boom():
            raise OperationalError('no such table: event')

        with self.assertRaises(OperationalError):
            retry_if_locked(boom)


class FileDatabaseLockTests(TransactionTestCase):
    def _open(self, path):
        import sqlite3
        conn = sqlite3.connect(path, timeout=5, isolation_level=None)
        configure_sqlite_connection(conn, name=path)
        return conn

    def test_deferred_upgrade_fails_immediately_on_a_file_database(self):
        path = str(Path(tempfile.mkdtemp()) / 'deferred.sqlite3')
        setup = self._open(path)
        setup.execute('CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)')
        setup.execute('INSERT INTO t(v) VALUES ("x")')
        setup.close()

        ready = threading.Event()
        hold = threading.Event()
        errors = []

        def reader():
            conn = self._open(path)
            try:
                conn.execute('BEGIN')
                conn.execute('SELECT * FROM t').fetchall()
                ready.set()
                hold.wait(2)
                t0 = time.time()
                conn.execute('INSERT INTO t(v) VALUES ("a")')
                conn.execute('COMMIT')
            except Exception as exc:
                errors.append((str(exc), time.time() - t0))
            finally:
                conn.close()

        def writer():
            conn = self._open(path)
            ready.wait(2)
            try:
                conn.execute('BEGIN IMMEDIATE')
                conn.execute('INSERT INTO t(v) VALUES ("b")')
                hold.set()
                time.sleep(0.2)
                conn.execute('COMMIT')
            finally:
                conn.close()

        threads = [threading.Thread(target=reader), threading.Thread(target=writer)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(errors), 1)
        self.assertIn('locked', errors[0][0].lower())
        self.assertLess(errors[0][1], 0.5)

    def test_immediate_transactions_wait_and_both_writes_land(self):
        path = str(Path(tempfile.mkdtemp()) / 'immediate.sqlite3')
        setup = self._open(path)
        setup.execute('CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)')
        setup.execute('INSERT INTO t(v) VALUES ("x")')
        setup.close()

        ready = threading.Event()
        hold = threading.Event()
        errors = []

        def reader():
            conn = self._open(path)
            try:
                conn.execute('BEGIN IMMEDIATE')
                conn.execute('SELECT * FROM t').fetchall()
                ready.set()
                hold.wait(2)
                conn.execute('INSERT INTO t(v) VALUES ("a")')
                conn.execute('COMMIT')
            except Exception as exc:
                errors.append(('reader', str(exc)))
            finally:
                conn.close()

        def writer():
            conn = self._open(path)
            ready.wait(2)
            try:
                conn.execute('BEGIN IMMEDIATE')
                conn.execute('INSERT INTO t(v) VALUES ("b")')
                hold.set()
                time.sleep(0.2)
                conn.execute('COMMIT')
            except Exception as exc:
                errors.append(('writer', str(exc)))
                hold.set()
            finally:
                conn.close()

        threads = [threading.Thread(target=reader), threading.Thread(target=writer)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        check = self._open(path)
        try:
            values = [row[0] for row in check.execute('SELECT v FROM t ORDER BY id')]
        finally:
            check.close()
        self.assertEqual(values, ['x', 'a', 'b'])


class DeferredUpgradeTests(TransactionTestCase):
    def test_read_then_write_waits_instead_of_failing_immediately(self):
        """A transaction that reads first must wait for the other writer.

        On 2026-12-27 this failed in 0.0s with "database is locked" even
        though busy_timeout was 5000: SQLite will not invoke the busy
        handler when a SHARED lock tries to upgrade.
        """
        started = threading.Event()
        writer_may_hold = threading.Event()
        errors = []

        def reader_then_write():
            close_old_connections()
            try:
                with transaction.atomic():
                    list(Event.objects.all()[:1])
                    started.set()
                    writer_may_hold.wait(2)
                    Event.objects.create(name='from-reader', is_event=True)
            except Exception as exc:
                errors.append(('reader', repr(exc)))
            finally:
                close_old_connections()

        def writer():
            close_old_connections()
            started.wait(2)
            try:
                def _write():
                    with transaction.atomic():
                        Event.objects.create(name='from-writer', is_event=True)
                        writer_may_hold.set()
                        time.sleep(0.25)
                # Django's test DB is shared-cache memory, which reports
                # SQLITE_LOCKED ("database table is locked") and does not
                # run the busy handler. Production is a file. Retry here
                # the same way ingest does. 2026-12-27.
                retry_if_locked(_write)
            except Exception as exc:
                errors.append(('writer', repr(exc)))
                writer_may_hold.set()
            finally:
                close_old_connections()

        threads = [
            threading.Thread(target=reader_then_write),
            threading.Thread(target=writer),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        names = set(Event.objects.values_list('name', flat=True))
        self.assertIn('from-reader', names)
        self.assertIn('from-writer', names)


class ConcurrentUpsertTests(TransactionTestCase):
    def test_threads_upsert_events_without_a_locked_error(self):
        poster = Account.objects.create(user='lock_club', forLocation='Berlin')
        errors = []

        def write(i):
            close_old_connections()
            try:
                upsert_event(
                    Event,
                    'LOCK%s__0__0' % i,
                    'LOCK%s' % i,
                    0,
                    {
                        'poster': poster,
                        'name': 'Night %s' % i,
                        'is_event': True,
                        'is_duplicate': False,
                    },
                )
            except Exception as exc:
                errors.append(repr(exc))
            finally:
                close_old_connections()

        threads = [threading.Thread(target=write, args=(i,)) for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(Event.objects.filter(shortcode__startswith='LOCK').count(), 8)

    def test_event_save_succeeds_while_another_thread_writes_logs(self):
        user = User.objects.create(email='lock-save@test.dev', usertype='admin')
        tok = jwt.encode({'id': user.id}, 'secret', algorithm='HS256')
        Account.objects.create(user='lock_save_acct', forLocation='Berlin')
        stop = threading.Event()
        log_errors = []

        def hammer_logs():
            close_old_connections()
            n = 0
            try:
                while not stop.is_set():
                    def _log(n=n):
                        Logs.objects.create(
                            scraped_at='t',
                            status='Step Progressed',
                            message='hammer %s' % n,
                        )
                    retry_if_locked(_log)
                    n += 1
            except Exception as exc:
                log_errors.append(repr(exc))
            finally:
                close_old_connections()

        hammer = threading.Thread(target=hammer_logs)
        hammer.start()
        try:
            response = self.client.post(
                '/v1/admin/event/',
                data={'events': [{
                    'name': 'Concurrent Save',
                    'isEvent': True,
                    'is_duplicate': False,
                    'poster': 'lock_save_acct',
                    'forLocation': 'Berlin',
                    'shortcode': 'LOCKSAVE1',
                    'sourceSlideIndex': 0,
                    'sourceOrdinal': 0,
                    'startDate': '2027-06-15',
                }]},
                content_type='application/json',
                HTTP_AUTHORIZATION='Token ' + tok,
            )
        finally:
            stop.set()
            hammer.join()
        self.assertEqual(log_errors, [])
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json().get('status'), 'success')
        self.assertTrue(Event.objects.filter(shortcode='LOCKSAVE1').exists())


class EventCreateLockRetryTests(TransactionTestCase):
    def test_admin_post_retries_a_locked_write_instead_of_failing_the_batch(self):
        user = User.objects.create(email='lock-retry@test.dev', usertype='admin')
        tok = jwt.encode({'id': user.id}, 'secret', algorithm='HS256')
        Account.objects.create(user='lock_retry_acct', forLocation='Berlin')
        calls = {'n': 0}
        real = upsert_event

        def flaky(*args, **kwargs):
            calls['n'] += 1
            if calls['n'] == 1:
                raise OperationalError('database is locked')
            return real(*args, **kwargs)

        with patch('event.views.upsert_event', side_effect=flaky):
            response = self.client.post(
                '/v1/admin/event/',
                data={'events': [{
                    'name': 'Retry Save',
                    'isEvent': True,
                    'is_duplicate': False,
                    'poster': 'lock_retry_acct',
                    'forLocation': 'Berlin',
                    'shortcode': 'LOCKRETRY1',
                    'sourceSlideIndex': 0,
                    'sourceOrdinal': 0,
                    'startDate': '2027-06-16',
                }]},
                content_type='application/json',
                HTTP_AUTHORIZATION='Token ' + tok,
            )
        self.assertGreaterEqual(calls['n'], 2)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json().get('status'), 'success')
        self.assertTrue(Event.objects.filter(shortcode='LOCKRETRY1').exists())
