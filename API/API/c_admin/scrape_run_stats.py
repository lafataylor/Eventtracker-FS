"""Per-run counters for the nightly scrape.

One `[RUN_SUMMARY]` JSON line is what the daily monitor greps. The same
text is stored on a Logs row (status "Run Summary") for that execution.
Counters are process-local: cron runs `manage.py run_scrape` in its own
process, so a second run does not share this state.

SQLite allows one writer. Worker threads take `db_write_lock` around
ORM writes and retry `database is locked`. The lock is re-entrant so a
log write that itself logs does not deadlock the same thread.
"""
import json
import logging
import threading
import time
from contextlib import contextmanager

logger = logging.getLogger('django')

_WRITE = threading.RLock()
_state_lock = threading.Lock()
_current = None


class RunStats(object):
    def __init__(self):
        self.lock = threading.Lock()
        self.accounts_checked = 0
        self.accounts_with_new_posts = 0
        self.apify_runs = 0
        self.apify_timeouts = 0
        self.posts_processed = 0
        self.events_created = 0
        self.openai_calls = 0
        self.openai_length_failures = 0
        self.openai_timeouts = 0
        self.media_failures = 0
        self.rate_limit_stops = 0
        self.malformed_skipped = 0
        self.dormant_skipped = 0
        self.nothing_new = 0
        # Wall clock: first begin() to last end() for that phase.
        self._phase_start = {}
        self._phase_end = {}

    def add(self, field, n=1):
        with self.lock:
            setattr(self, field, getattr(self, field) + n)

    def set(self, field, value):
        with self.lock:
            setattr(self, field, value)

    def phase_begin(self, name):
        now = time.monotonic()
        with self.lock:
            self._phase_start.setdefault(name, now)

    def phase_end(self, name):
        now = time.monotonic()
        with self.lock:
            self._phase_start.setdefault(name, now)
            self._phase_end[name] = now

    def phase_seconds(self, name):
        with self.lock:
            start = self._phase_start.get(name)
            if start is None:
                return 0.0
            end = self._phase_end.get(name, time.monotonic())
            return max(0.0, end - start)


def begin_run():
    """Start a fresh counter set for this process's scrape."""
    global _current
    with _state_lock:
        _current = RunStats()
        return _current


def current():
    return _current


def add_count(field, n=1):
    stats = _current
    if stats is not None:
        stats.add(field, n)


def set_count(field, value):
    stats = _current
    if stats is not None:
        stats.set(field, value)


def phase_begin(name):
    stats = _current
    if stats is not None:
        stats.phase_begin(name)


def phase_end(name):
    stats = _current
    if stats is not None:
        stats.phase_end(name)


@contextmanager
def phase(name):
    phase_begin(name)
    try:
        yield
    finally:
        phase_end(name)


def summary_dict():
    stats = _current or RunStats()
    phases = {}
    for name in ('profile', 'post_fetch', 'uploads', 'extraction', 'filters'):
        phases[name] = round(stats.phase_seconds(name), 3)
    return {
        'accounts_checked': stats.accounts_checked,
        'accounts_with_new_posts': stats.accounts_with_new_posts,
        'apify_runs': stats.apify_runs,
        'apify_timeouts': stats.apify_timeouts,
        'posts_processed': stats.posts_processed,
        'events_created': stats.events_created,
        'openai_calls': stats.openai_calls,
        'openai_length_failures': stats.openai_length_failures,
        'openai_timeouts': stats.openai_timeouts,
        'media_failures': stats.media_failures,
        'rate_limit_stops': stats.rate_limit_stops,
        'malformed_skipped': stats.malformed_skipped,
        'dormant_skipped': stats.dormant_skipped,
        'nothing_new': stats.nothing_new,
        'phase_s': phases,
    }


def summary_line():
    return '[RUN_SUMMARY] ' + json.dumps(summary_dict(), sort_keys=True)


def emit_run_summary(exec_id=None):
    """Log the greppable line and store it on this execution."""
    line = summary_line()
    logger.info(line)
    if exec_id is None:
        return line
    try:
        from django.utils import timezone
        from .models import Logs
        Logs.objects.create(
            scraped_at=timezone.now().strftime('%Y-%m-%d %H:%M:%S'),
            execution_id=exec_id,
            status='Run Summary',
            message=line,
        )
    except Exception:
        logger.exception('[RUN_SUMMARY] could not store the summary row')
    return line


@contextmanager
def db_write_lock():
    """Serialize SQLite writes across scrape worker threads.

    Does not close the Django connection: the test suite's transaction
    lives on the calling thread, and closing it would hide uncommitted
    rows. Worker threads open their own connection (Django connections
    are thread-local).
    """
    with _WRITE:
        yield


def run_db_write(fn, *args, **kwargs):
    """Run `fn` under the write lock, retrying SQLite's locked error."""
    from django.db import OperationalError
    delay = 0.05
    last = None
    for attempt in range(6):
        try:
            with db_write_lock():
                return fn(*args, **kwargs)
        except OperationalError as exc:
            last = exc
            if 'locked' not in str(exc).lower() or attempt == 5:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 1.0)
    raise last
