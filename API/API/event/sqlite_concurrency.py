"""Keep concurrent SQLite writers from failing the nightly scrape.

The scrape runs as its own process (`manage.py run_scrape`) and saves
events by POSTing to gunicorn. Both open the same `db.sqlite3`. SQLite
allows one writer. Two failures showed up with SCRAPE_CONCURRENCY=4
(2026-12-17 "database is locked", 2026-12-18 Server Processing Error):

1. Django starts transactions with deferred BEGIN. The first SELECT
   takes SHARED; the following INSERT tries to upgrade. If another
   connection is writing, SQLite returns SQLITE_BUSY immediately and
   does **not** invoke the busy handler (deadlock avoidance). Measured
   2026-12-27: that upgrade failed in 0.0s with busy_timeout=5000.
   `get_or_create` in `upsert_event` is that read-then-write.
2. The process-local scrape write lock cannot cover gunicorn workers,
   and a 5s busy timeout is short when four event batches and the
   scrape's Logs writes overlap. The event POST then returned
   ServerProcessingError and the batch was lost for that attempt.

BEGIN IMMEDIATE takes the write lock up front, so waiters use the busy
handler. WAL lets readers proceed during a write. A bounded retry
covers a lock that still outlives the timeout.
"""
import logging
import time

from django.db import OperationalError

logger = logging.getLogger('django')

# 20s: long enough for a burst of event upserts, short enough that a
# stuck writer still surfaces. Purge/backup run hours away from the
# scrape; do not stretch this into the backup window. 2026-12-27.
BUSY_TIMEOUT_MS = 20000
BUSY_TIMEOUT_S = BUSY_TIMEOUT_MS / 1000.0

_IMMEDIATE_FLAG = '_lafaslist_sqlite_immediate'


def is_locked_error(exc):
    text = str(exc).lower()
    return 'locked' in text or 'busy' in text


def retry_if_locked(fn, *args, **kwargs):
    """Call `fn`, retrying SQLite locked/busy errors with backoff."""
    delay = 0.05
    last = None
    attempts = 8
    for attempt in range(attempts):
        try:
            return fn(*args, **kwargs)
        except OperationalError as exc:
            last = exc
            if not is_locked_error(exc) or attempt == attempts - 1:
                raise
            logger.warning(
                'SQLite locked on attempt %s/%s; retrying in %.2fs: %s',
                attempt + 1, attempts, delay, exc,
            )
            time.sleep(delay)
            delay = min(delay * 2, 1.0)
    raise last


def _is_memory_db(name):
    text = str(name or '')
    return (
        text == ':memory:'
        or 'mode=memory' in text
        or text.startswith('file:memorydb')
    )


def configure_sqlite_connection(raw, name=None):
    """Apply wait and WAL on one sqlite3 connection."""
    raw.execute('PRAGMA busy_timeout = %d' % BUSY_TIMEOUT_MS)
    if _is_memory_db(name):
        return
    raw.execute('PRAGMA journal_mode = WAL')
    # NORMAL is the WAL pairing: durable enough, shorter write locks
    # than FULL. 2026-12-27.
    raw.execute('PRAGMA synchronous = NORMAL')


def _on_connect(sender, connection, **kwargs):
    """Configure a newly opened Django SQLite connection.

    Module-level so the receiver outlives install_sqlite_concurrency().
    Django's Signal.connect() defaults to weak=True; a nested function
    was garbage-collected as soon as install returned, leaving live file
    DBs in journal_mode=delete. Production 2026-12-27 (`65eba74`):
    connection_created had 0 live receivers.
    """
    if connection.vendor != 'sqlite':
        return
    raw = getattr(connection, 'connection', None)
    if raw is None:
        return
    configure_sqlite_connection(
        raw, name=connection.settings_dict.get('NAME'))


def install_sqlite_concurrency():
    """Patch Django's SQLite backend once per process.

    Django 5.0 has no transaction_mode option (that arrived in 5.1).
    Production is 5.0.6, so IMMEDIATE is installed here.
    """
    from django.db.backends.signals import connection_created
    from django.db.backends.sqlite3.base import DatabaseWrapper

    # weak=False keeps the receiver even if a future refactor nests it
    # again. dispatch_uid makes a second install replace the same slot
    # instead of stacking handlers. 2026-12-27.
    connection_created.connect(
        _on_connect,
        dispatch_uid='event_sqlite_concurrency',
        weak=False,
    )

    if getattr(DatabaseWrapper, _IMMEDIATE_FLAG, False):
        return

    def _begin_immediate(self):
        # Django 5.0 issues deferred BEGIN here. IMMEDIATE takes RESERVED
        # at the start so a later write waits on busy_timeout instead of
        # failing the SHARED-to-RESERVED upgrade. 2026-12-27.
        self.cursor().execute('BEGIN IMMEDIATE')

    DatabaseWrapper._start_transaction_under_autocommit = _begin_immediate
    setattr(DatabaseWrapper, _IMMEDIATE_FLAG, True)
