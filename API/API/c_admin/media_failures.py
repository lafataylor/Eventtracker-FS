"""Hold LastRun when a post fails only because its media did not download.

2026-12-27: ``process_post`` catches download errors and returns no
slides. ``clean_label_and_save`` then called ``update_last_run``, so the
next night's ``onlyPostsNewerThan`` window skipped the failed post for
good. Media failures now stay in this account's retry set and
``update_last_run`` leaves the marker alone.

A URL that is gone for good would otherwise retry every night. After
``MEDIA_FAIL_GIVE_UP_NIGHTS`` distinct nights (default 3) the post link
is blacklisted and LastRun may advance.
"""
import logging
import os
import threading

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger('django')

_lock = threading.Lock()
_failures = {}


def _raw(name, default):
    if name in os.environ:
        raw = os.environ[name]
        if raw is not None and str(raw).strip() != '':
            return raw
    raw = getattr(settings, name, default)
    if raw is None or (isinstance(raw, str) and raw.strip() == ''):
        return default
    return raw


def give_up_nights():
    try:
        value = int(float(_raw('MEDIA_FAIL_GIVE_UP_NIGHTS', 3)))
    except (TypeError, ValueError):
        return 3
    return max(1, value)


def reset_account(account):
    with _lock:
        _failures[account] = []


def note_media_failure(account, shortcode, post_link, url, error=None):
    """Record one post whose media could not be downloaded this run."""
    from .scraper import log_step_failed

    entry = {
        'shortcode': shortcode,
        'post_link': post_link,
        'url': url,
    }
    with _lock:
        bucket = _failures.setdefault(account, [])
        if not any(item['shortcode'] == shortcode for item in bucket):
            bucket.append(entry)
    message = (
        '[MEDIA_FAIL] account=%s shortcode=%s link=%s url=%s'
        % (account, shortcode, post_link, url)
    )
    if error is not None:
        message = '%s error=%s' % (message, error)
    logger.error(message)
    try:
        log_step_failed(message)
    except Exception:
        logger.warning('could not write media-failure log for %s', shortcode)


def _account_failures(account):
    with _lock:
        return list(_failures.get(account) or [])


def _fail_nights(account, shortcode):
    """Distinct calendar dates with a [MEDIA_FAIL] log for this post."""
    from .models import Logs

    needle = '[MEDIA_FAIL] account=%s shortcode=%s' % (account, shortcode)
    dates = set()
    rows = Logs.objects.filter(
        status='Step Failed', message__contains=needle,
    ).values_list('scraped_at', flat=True)
    for stamped in rows:
        if stamped:
            dates.add(str(stamped)[:10])
    today = timezone.now().strftime('%Y-%m-%d')
    dates.add(today)
    return len(dates)


def should_hold_last_run(account):
    """True when this account still has a media failure worth retrying.

    Posts that have already failed on ``give_up_nights`` distinct nights
    are blacklisted and no longer hold LastRun.
    """
    from .scraper import blacklist_link

    retryable = []
    for entry in _account_failures(account):
        nights = _fail_nights(account, entry['shortcode'])
        if nights >= give_up_nights():
            link = entry.get('post_link')
            logger.error(
                '[MEDIA_FAIL] account=%s shortcode=%s failed on %s nights; '
                'giving up and allowing LastRun to advance',
                account, entry['shortcode'], nights,
            )
            if link:
                try:
                    blacklist_link(link)
                except Exception:
                    logger.warning(
                        'could not blacklist given-up post %s', link,
                    )
            continue
        retryable.append(entry)
    if retryable:
        logger.error(
            '[MEDIA_FAIL] account=%s %s post(s) failed media download; '
            'NOT advancing LastRun',
            account, len(retryable),
        )
        return True
    return False
