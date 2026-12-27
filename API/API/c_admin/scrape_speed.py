"""Faster, cheaper nightly scrape. Every knob is an env var or setting.

Measured on run 575 (2026-12-13): 612 accounts, 241 minutes. Each account
paid two blocking Apify runs (~16s median) even when 491 of them had
nothing new. This module batches usernames, asks the profile actor first,
and only fetches posts when that profile shows something newer than LastRun.

SCRAPE_SPEEDUPS=false keeps the old one-account loop in clean_download_images.
The other settings still apply there (timeouts, media retries, extraction
caps, end-of-scrape filters, malformed-username skip) because those sit on
the shared functions. See the PR description for the full rollback list.
"""
import logging
import os
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone as datetime_timezone

from apify_client import ApifyClient
from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from .instagram_handle import is_instagram_handle
from .scrape_run_stats import add_count, current, phase

logger = logging.getLogger('django')

# Nightly post scraper cap. Same number clean_scrape_using_apify sent per
# account; on this actor it is per username, not a total for the batch.
POST_RESULTS_LIMIT = 5

# Profile latestPosts are "complete enough" to skip the post actor only
# for a handful of new posts. More than this, or a sidecar with no slide
# images, falls back to instagram-post-scraper. 2026-12-13.
LATEST_POSTS_DIRECT_MAX = 2

_TYPE_MAP = {
    'GraphSidecar': 'Sidecar',
    'Sidecar': 'Sidecar',
    'Carousel': 'Sidecar',
    'GraphImage': 'Image',
    'Image': 'Image',
    'GraphVideo': 'Video',
    'Video': 'Video',
    'Reel': 'Video',
    'Clips': 'Video',
}

_TIMEOUT_STATUSES = frozenset({'RUNNING', 'TIMED-OUT', 'TIMING-OUT', 'ABORTING'})

_upload_sem = None
_extract_sem = None


class ApifyTimeout(Exception):
    """The actor run did not finish inside the configured wait.

    Callers must not advance LastRun for the accounts on this run, so the
    posts are still inside tomorrow's onlyPostsNewerThan window.
    """

    def __init__(self, accounts, detail):
        self.accounts = list(accounts or [])
        super(ApifyTimeout, self).__init__(detail)


def _raw(name, default):
    """Env wins over Django settings. A blank value counts as unset."""
    if name in os.environ:
        raw = os.environ[name]
        if raw is not None and str(raw).strip() != '':
            return raw
    raw = getattr(settings, name, default)
    if raw is None or (isinstance(raw, str) and raw.strip() == ''):
        return default
    return raw


def _bool(name, default):
    raw = _raw(name, default)
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if text in ('1', 'true', 'yes', 'on'):
        return True
    if text in ('0', 'false', 'no', 'off'):
        return False
    logger.warning('%s=%r is not on/off; using %s', name, raw, default)
    return default


def _int(name, default, minimum=None):
    raw = _raw(name, default)
    try:
        value = int(float(raw))
    except (TypeError, ValueError):
        logger.warning('%s=%r is not a number; using %s', name, raw, default)
        value = default
    if minimum is not None and value < minimum:
        return minimum
    return value


def fast_scrape_enabled():
    """Master switch for batching, profile-first, and the worker pool."""
    return _bool('SCRAPE_SPEEDUPS', True)


def batch_size():
    return _int('APIFY_BATCH_SIZE', 30, minimum=1)


def scrape_concurrency():
    return _int('SCRAPE_CONCURRENCY', 4, minimum=1)


def profile_first_enabled():
    return _bool('SCRAPE_PROFILE_FIRST', True)


def profile_cache_days():
    return _int('PROFILE_CACHE_DAYS', 7, minimum=0)


def apify_timeout_secs():
    """0 omits timeout_secs (the old unbounded actor run). Default 300."""
    return _int('APIFY_TIMEOUT_SECS', 300, minimum=0)


def apify_wait_secs():
    """0 omits wait_secs (the client blocks until Apify finishes). Default 300."""
    return _int('APIFY_WAIT_SECS', 300, minimum=0)


def media_retry_attempts():
    return _int('MEDIA_RETRY_ATTEMPTS', 2, minimum=1)


def media_retry_waits():
    """Seconds to sleep after each failed attempt, except the last.

    Default "2,5": two attempts sleep 2s between them. A third attempt
    would sleep 5s before it. MEDIA_RETRY_ATTEMPTS=5 and
    MEDIA_RETRY_WAITS=15 restores the old 5x15s behaviour.
    """
    raw = _raw('MEDIA_RETRY_WAITS', '2,5')
    waits = []
    for part in str(raw).split(','):
        part = part.strip()
        if not part:
            continue
        try:
            waits.append(max(0.0, float(part)))
        except ValueError:
            logger.warning('MEDIA_RETRY_WAITS=%r has a non-number; using 2,5', raw)
            return [2.0, 5.0]
    return waits or [2.0, 5.0]


def extraction_max_tokens():
    return _int('EXTRACTION_MAX_TOKENS', 4000, minimum=1)


def extraction_timeout_secs():
    """0 omits the request timeout. Default 60."""
    return _int('EXTRACTION_TIMEOUT_SECS', 60, minimum=0)


def upload_workers():
    return _int('SLIDE_UPLOAD_WORKERS', 5, minimum=1)


def extraction_workers():
    return _int('EXTRACTION_WORKERS', 5, minimum=1)


def end_filter_current_run_only():
    return _bool('SCRAPE_END_CURRENT_RUN_ONLY', True)


def end_filter_429_stop():
    """Stop caption reads after this many consecutive HTTP 429s. 0 = never."""
    return _int('SCRAPE_END_429_STOP', 3, minimum=0)


def dormant_tiering_enabled():
    return _bool('DORMANT_TIERING', False)


def dormant_days():
    return _int('DORMANT_DAYS', 21, minimum=1)


def dormant_every_n():
    return _int('DORMANT_EVERY_N', 2, minimum=1)


def configure_limits():
    """Caps for slide uploads and OpenAI calls across the whole run.

    SCRAPE_CONCURRENCY accounts can be in flight together. These
    semaphores keep uploads and extraction at their own worker counts
    instead of multiplying the two.
    """
    global _upload_sem, _extract_sem
    _upload_sem = threading_semaphore(upload_workers())
    _extract_sem = threading_semaphore(extraction_workers())


def threading_semaphore(n):
    import threading
    return threading.Semaphore(max(1, n))


class _Limit(object):
    def __init__(self, kind):
        self.kind = kind

    def __enter__(self):
        sem = _upload_sem if self.kind == 'upload' else _extract_sem
        self._sem = sem
        if sem is not None:
            sem.acquire()
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._sem is not None:
            self._sem.release()
        return False


def limit(kind):
    return _Limit(kind)


def retry_media(operation):
    """Run `operation` up to MEDIA_RETRY_ATTEMPTS times.

    Sleeps only between attempts. The last failure is counted once and
    re-raised so the caller can skip that slide.
    """
    attempts = media_retry_attempts()
    waits = media_retry_waits()
    last = None
    for i in range(attempts):
        try:
            return operation()
        except Exception as exc:
            last = exc
            if i + 1 >= attempts:
                add_count('media_failures')
                raise
            delay = waits[i] if i < len(waits) else waits[-1]
            if delay:
                time.sleep(delay)
    raise last


def batched(items, size):
    size = max(1, int(size))
    buf = []
    for item in items:
        buf.append(item)
        if len(buf) >= size:
            yield buf
            buf = []
    if buf:
        yield buf


def map_workers(workers, fn, items):
    """Map `fn` over `items`. One worker runs on this thread.

    A pool of 1 still uses another thread, which cannot see Django's
    test transaction. Inline keeps LastRun updates on the caller.
    """
    items = list(items)
    workers = max(1, int(workers))
    if workers <= 1 or len(items) <= 1:
        return [fn(item) for item in items]

    def wrapped(item):
        close_old_connections()
        try:
            return fn(item)
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(wrapped, items))


def dormant_slot(username, every_n):
    """Stable 0..every_n-1 bucket for this handle. crc32, not Python hash."""
    every_n = max(1, int(every_n))
    return zlib.crc32((username or '').encode('utf-8')) % every_n


def dormant_due(username, latest_post_at, today, enabled, dormant_days_n, every_n):
    """Whether to check this account tonight.

    Tiering off, or no known post date: always due (a missing date must
    not hide a new account). A post inside the last `dormant_days_n`
    days: always due. Older than that: one night out of every_n, chosen
    by the handle so the quiet accounts do not all land on the same night.
    """
    if not enabled:
        return True
    if latest_post_at is None or today is None:
        return True
    if isinstance(latest_post_at, datetime):
        if timezone.is_aware(latest_post_at):
            last_day = timezone.localtime(latest_post_at).date()
        else:
            last_day = latest_post_at.date()
    else:
        last_day = latest_post_at
    age = (today - last_day).days
    if age < dormant_days_n:
        return True
    every_n = max(1, int(every_n))
    return dormant_slot(username, every_n) == (today.toordinal() % every_n)


def _latest_post_at_for(username):
    from .models import Account
    latest = None
    for row in Account.objects.filter(user=username):
        stamp = row.latest_post_at
        if stamp is not None and (latest is None or stamp > latest):
            latest = stamp
    return latest


def account_skip_reason(username, today=None):
    """'malformed', 'dormant', or None when the account should be fetched."""
    if not is_instagram_handle(username or ''):
        return 'malformed'
    if not dormant_tiering_enabled():
        return None
    if today is None:
        today = timezone.localdate()
    due = dormant_due(
        username,
        _latest_post_at_for(username),
        today,
        True,
        dormant_days(),
        dormant_every_n(),
    )
    if not due:
        return 'dormant'
    return None


def _looks_like_timeout(exc):
    name = type(exc).__name__.lower()
    if 'timeout' in name:
        return True
    text = str(exc).lower()
    return 'timed out' in text or 'timeout' in text


def _abort_run(client, run):
    run_id = run.get('id') if isinstance(run, dict) else None
    if not run_id or not hasattr(client, 'run'):
        return
    try:
        client.run(run_id).abort()
    except Exception as exc:
        logger.warning('[APIFY_TIMEOUT] abort failed for run %s: %s', run_id, exc)


def call_actor(client, actor_name, run_input, accounts=None):
    """Start one actor run with the configured timeout and wait.

    A missing status (the unit-test fakes) counts as finished. RUNNING
    after wait_secs, or a timeout exception, aborts the run and raises
    ApifyTimeout. The caller leaves LastRun where it is.
    """
    kwargs = {}
    timeout = apify_timeout_secs()
    wait = apify_wait_secs()
    if timeout:
        kwargs['timeout_secs'] = timeout
    if wait:
        kwargs['wait_secs'] = wait
    add_count('apify_runs')
    try:
        run = client.actor(actor_name).call(run_input=run_input, **kwargs)
    except ApifyTimeout:
        raise
    except Exception as exc:
        if _looks_like_timeout(exc):
            add_count('apify_timeouts')
            logger.error(
                '[APIFY_TIMEOUT] actor=%s accounts=%s err=%s',
                actor_name, accounts, exc,
            )
            raise ApifyTimeout(accounts, str(exc))
        raise
    status = ''
    if isinstance(run, dict) and run.get('status'):
        status = str(run.get('status')).upper()
    if status in _TIMEOUT_STATUSES:
        add_count('apify_timeouts')
        logger.error(
            '[APIFY_TIMEOUT] actor=%s status=%s accounts=%s run=%s',
            actor_name, status, accounts, run.get('id') if isinstance(run, dict) else None,
        )
        _abort_run(client, run)
        raise ApifyTimeout(accounts, status)
    if status == 'FAILED':
        detail = run.get('statusMessage') if isinstance(run, dict) else status
        raise RuntimeError('Apify run failed: %s' % detail)
    return run


def item_owner(item):
    """Username a post or profile row belongs to, without a leading @."""
    if not isinstance(item, dict):
        return None
    for key in ('ownerUsername', 'ownerUserName', 'owner_username', 'username'):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip().lstrip('@')
    owner = item.get('owner')
    if isinstance(owner, dict):
        for key in ('username', 'userName'):
            value = owner.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip().lstrip('@')
    return None


def _apify_name(account):
    """Handle Apify should be given. Stored rows may include a leading @."""
    return (account or '').strip().lstrip('@')


def _match_name(owner, expected):
    if not owner:
        return None
    folded = {_apify_name(name).casefold(): name for name in expected}
    return folded.get(_apify_name(owner).casefold())


def normalize_feed_item(item):
    """Shape a profile latestPost or a post-scraper row for process_post.

    Profile rows sometimes say GraphSidecar and put slide URLs on
    childPosts instead of images. Returns None when there is no shortcode.
    """
    if not isinstance(item, dict):
        return None
    out = dict(item)
    short = out.get('shortCode') or out.get('shortcode') or out.get('code')
    if not short:
        return None
    out['shortCode'] = short
    raw_type = out.get('type') or ''
    mapped = _TYPE_MAP.get(raw_type)
    images = _image_urls(out)
    if mapped is None and images and len(images) > 1:
        mapped = 'Sidecar'
    if mapped == 'Sidecar' or (images and len(images) > 1):
        out['type'] = 'Sidecar'
        if images:
            out['images'] = images
    elif mapped:
        out['type'] = mapped
    elif out.get('videoUrl'):
        out['type'] = 'Video'
    elif out.get('displayUrl'):
        out['type'] = 'Image'
    return out


def _image_urls(item):
    urls = []
    for child in item.get('childPosts') or []:
        if isinstance(child, dict):
            url = child.get('displayUrl') or child.get('imageUrl') or child.get('url')
            if url:
                urls.append(url)
    if urls:
        return urls
    for image in item.get('images') or []:
        if isinstance(image, str) and image:
            urls.append(image)
        elif isinstance(image, dict):
            url = image.get('url') or image.get('displayUrl')
            if url:
                urls.append(url)
    return urls


def _post_timestamp(item):
    from .scraper import parse_item_timestamp_to_float
    if not isinstance(item, dict):
        return None
    return parse_item_timestamp_to_float(
        item.get('timestamp') or item.get('takenAt') or item.get('taken_at')
    )


def _post_is_complete(item):
    """True when process_post has the fields it needs for this post type."""
    norm = normalize_feed_item(item)
    if not norm or not norm.get('shortCode') or _post_timestamp(norm) is None:
        return False
    kind = norm.get('type')
    if kind == 'Sidecar':
        return bool(norm.get('images'))
    if kind == 'Image':
        return bool(norm.get('displayUrl'))
    if kind == 'Video':
        return bool(norm.get('displayUrl') or norm.get('videoUrl'))
    return False


def decide_from_profile(profile, cutoff_ts):
    """'skip', 'use', or 'fetch', plus posts to use directly.

    latestPosts is missing: unsure, fetch. An empty list: the account has
    no posts. One or two complete posts newer than the cutoff: use them.
    Anything incomplete, untimestamped, or longer than that: fetch.
    """
    if not isinstance(profile, dict):
        return 'fetch', []
    if 'latestPosts' not in profile and 'latest_posts' not in profile:
        return 'fetch', []
    posts = profile.get('latestPosts')
    if posts is None:
        posts = profile.get('latest_posts') or []
    if not isinstance(posts, list):
        return 'fetch', []
    if not posts:
        return 'skip', []
    stamped = []
    for post in posts:
        ts = _post_timestamp(post)
        if ts is None:
            return 'fetch', []
        stamped.append((ts, post))
    if cutoff_ts is None:
        newer = [post for _ts, post in stamped]
    else:
        newer = [post for ts, post in stamped if ts >= cutoff_ts]
        if not newer:
            return 'skip', []
    if len(newer) > LATEST_POSTS_DIRECT_MAX:
        return 'fetch', []
    if not all(_post_is_complete(post) for post in newer):
        return 'fetch', []
    return 'use', [normalize_feed_item(post) for post in newer]


def _cutoff_ts(account):
    from .scraper import apify_newer_than_margin, last_run_marker_timestamp
    ts = last_run_marker_timestamp(account)
    if ts is None:
        return None
    return ts - apify_newer_than_margin().total_seconds()


def _account_rows(username):
    from .models import Account
    return list(Account.objects.filter(user=username))


def profile_cache_fresh(row, now=None):
    days = profile_cache_days()
    if days <= 0 or row is None or row.profile_cached_at is None:
        return False
    if not (row.profile_bio or row.profile_external_url):
        return False
    if now is None:
        now = timezone.now()
    return (now - row.profile_cached_at) < timedelta(days=days)


def _cache_row(username):
    rows = _account_rows(username)
    return rows[0] if rows else None


def remember_profile(username, profile, now=None):
    """Store bio at most every PROFILE_CACHE_DAYS. Always store the newest post time.

    A fresh cache is not rewritten, and its cached_at is not bumped, so
    the bio actually refreshes once the window ends. latest_post_at moves
    every time the profile actor reports a timestamp: dormant tiering
    reads it.
    """
    if not profile:
        return
    rows = _account_rows(username)
    if not rows:
        return
    if now is None:
        now = timezone.now()
    bio = profile.get('biography')
    ext = profile.get('externalUrl')
    if ext is None:
        ext = profile.get('externalUrlShimmed')
    latest_ts = None
    posts = profile.get('latestPosts') if isinstance(profile.get('latestPosts'), list) else None
    if posts is None and isinstance(profile.get('latest_posts'), list):
        posts = profile.get('latest_posts')
    for post in posts or []:
        ts = _post_timestamp(post)
        if ts is not None and (latest_ts is None or ts > latest_ts):
            latest_ts = ts
    latest_dt = None
    if latest_ts is not None:
        latest_dt = datetime.fromtimestamp(latest_ts, tz=datetime_timezone.utc)
    for row in rows:
        fresh = profile_cache_fresh(row, now)
        fields = []
        if not fresh:
            if bio is not None:
                row.profile_bio = bio
                fields.append('profile_bio')
            if ext is not None:
                row.profile_external_url = ext
                fields.append('profile_external_url')
            row.profile_cached_at = now
            fields.append('profile_cached_at')
        if latest_dt is not None:
            row.latest_post_at = latest_dt
            fields.append('latest_post_at')
        if fields:
            row.save(update_fields=fields)


def _bio_pair(username, profile):
    bio = None
    ext = None
    if isinstance(profile, dict):
        bio = profile.get('biography')
        ext = profile.get('externalUrl')
    row = _cache_row(username)
    if row is not None:
        if not bio and row.profile_bio:
            bio = row.profile_bio
        if not ext and row.profile_external_url:
            ext = row.profile_external_url
    return bio, ext


def _needs_profile_fetch(username):
    """New accounts are always fetched. A fresh bio cache skips the profile
    actor only when profile-first is off (that call existed to read the bio).

    Profile-first stays on the actor every night it checks the account:
    the cached bio does not say whether they posted today.
    """
    if profile_first_enabled():
        return True
    row = _cache_row(username)
    if row is None:
        return True
    return not profile_cache_fresh(row)


def _run_batches(client, actor_name, batches, build_input):
    """Return (items_by_account, timed_out_accounts). One batch is one run."""
    found = {name: [] for batch in batches for name in batch}
    timed_out = []

    def one(batch):
        run_input = build_input(batch)
        try:
            run = call_actor(client, actor_name, run_input, batch)
        except ApifyTimeout:
            return batch, None, True
        dataset_id = run.get('defaultDatasetId') if isinstance(run, dict) else None
        items = []
        if dataset_id:
            items = list(client.dataset(dataset_id).iterate_items())
        return batch, items, False

    for batch, items, timeout in map_workers(scrape_concurrency(), one, batches):
        if timeout:
            timed_out.extend(batch)
            continue
        for item in items or []:
            owner = _match_name(item_owner(item), batch)
            if owner is None and len(batch) == 1:
                owner = batch[0]
            elif owner is None:
                logger.warning(
                    '[APIFY_BATCH] %s row has no ownerUsername; not assigned (batch=%s)',
                    actor_name, batch,
                )
                continue
            found.setdefault(owner, []).append(item)
    return found, timed_out


def _post_input(batch):
    from .scraper import only_posts_newer_than_iso
    payload = {
        'username': [_apify_name(name) for name in batch],
        'resultsLimit': POST_RESULTS_LIMIT,
    }
    # Accounts with no LastRun are batched on their own, so this min() is
    # the oldest cutoff among accounts that all have one. process_post
    # drops posts a tighter account already stored.
    cutoffs = []
    for account in batch:
        iso = only_posts_newer_than_iso(account)
        if iso:
            cutoffs.append(iso)
    if cutoffs and len(cutoffs) == len(batch):
        payload['onlyPostsNewerThan'] = min(cutoffs)
        payload['skipPinnedPosts'] = True
        logger.info(
            '[APIFY_NEWER_THAN] batch=%s onlyPostsNewerThan=%s skipPinnedPosts=true',
            batch, payload['onlyPostsNewerThan'],
        )
    return payload


def _split_fetch_accounts(accounts):
    """Keep no-cutoff accounts out of a batch that would otherwise drop the filter."""
    from .scraper import only_posts_newer_than_iso
    with_cutoff = []
    without = []
    for account in accounts:
        if only_posts_newer_than_iso(account):
            with_cutoff.append(account)
        else:
            without.append(account)
    return with_cutoff, without


def _real_posts(items):
    real = []
    missing = 0
    for item in items or []:
        norm = normalize_feed_item(item)
        if not norm:
            missing += 1
            continue
        real.append(norm)
    return real, missing


def _process_account(account, items, profile, flags, exec_id, headers,
                     images_to_upload, locations, client):
    """Download, label, and save one account. Returns the saved-event count.

    Items with no shortcode are not handed to process_post: that path
    wrote a Logs row per empty account ("No shortcode found for post")
    and run 575 had 452 of them. One line here is enough.
    """
    from .scraper import (
        _safe_extend_story_objects,
        clean_label_and_save,
        fetch_last_run,
        get_path_for_images,
        log_sub_completion,
        log_sub_failure,
        log_sub_progress,
        process_post,
        update_last_run,
    )
    enable_feed, enable_stories = flags.get(account, (True, False))
    from .media_failures import reset_account
    reset_account(account)
    real, missing = _real_posts(items)
    if missing and not real:
        logger.info(
            '[NOTHING_NEW] account=%s ignored %s items with no shortcode',
            account, missing,
        )
    bio, ext = _bio_pair(account, profile)
    last_fetched = fetch_last_run(account)
    image_objects = []
    if enable_feed:
        for item in real:
            image_objects.extend(
                process_post(item, account, bio, ext, last_fetched) or []
            )
        add_count('posts_processed', len(real))
    if enable_stories:
        _safe_extend_story_objects(
            image_objects, account, bio, ext, last_fetched, client,
        )
    import json
    import os
    os.makedirs('posters', exist_ok=True)
    output_file_path = 'posters/%s_%s.json' % (account, int(time.time() * 1000))
    with open(output_file_path, 'w') as handle:
        json.dump(image_objects, handle)
    images_to_upload['users'][account] = {}
    images_to_upload['users'][account].update(
        get_path_for_images(account, output_file_path, 0)
    )
    log_sub_progress(account, exec_id)
    try:
        saved = clean_label_and_save(
            account, exec_id, output_file_path, images_to_upload, headers,
            ','.join(sorted(locations)) if locations else None,
        )
    except Exception as exc:
        logger.error('[SCRAPE] labelling failed for %s: %s', account, exc)
        log_sub_failure(account, exec_id)
        return 0
    log_sub_completion(account, exec_id, saved or 0)
    if saved is None:
        # clean_label_and_save returns None only on a path that already
        # decided not to advance LastRun. Don't second-guess it.
        return 0
    return saved or 0


def run_fast_scrape(processed_accounts, flags, exec_id, headers, images_to_upload):
    """Batched profile-first scrape. Returns the number of events saved."""
    from .scraper import log_step_completed, log_sub_failure, update_last_run

    if current() is None:
        from .scrape_run_stats import begin_run
        begin_run()
    configure_limits()

    skipped_malformed = []
    skipped_dormant = []
    accounts = []
    locations_for = {}
    for account, locations in processed_accounts.items():
        reason = account_skip_reason(account)
        if reason == 'malformed':
            skipped_malformed.append(account)
            logger.warning('[USERNAME] skipping malformed username %r', account)
            continue
        if reason == 'dormant':
            skipped_dormant.append(account)
            logger.info('[DORMANT] skipping %s this night', account)
            continue
        accounts.append(account)
        locations_for[account] = locations
    add_count('malformed_skipped', len(skipped_malformed))
    add_count('dormant_skipped', len(skipped_dormant))
    if skipped_malformed:
        logger.warning(
            '[USERNAME] skipped %s malformed usernames', len(skipped_malformed),
        )
    if skipped_dormant:
        logger.info('[DORMANT] skipped %s accounts this night', len(skipped_dormant))
    set_checked = len(accounts)
    from .scrape_run_stats import set_count
    set_count('accounts_checked', set_checked)

    client = ApifyClient(os.getenv('APIFY_API_KEY'))
    profiles = {}
    timed_out = set()

    need_profile = [account for account in accounts if _needs_profile_fetch(account)]
    with phase('profile'):
        if need_profile:
            found, failed = _run_batches(
                client,
                'apify/instagram-profile-scraper',
                list(batched(need_profile, batch_size())),
                lambda batch: {'usernames': [_apify_name(name) for name in batch]},
            )
            for account, items in found.items():
                if items:
                    profiles[account] = items[0]
                    remember_profile(account, items[0])
            timed_out.update(failed)

    decisions = {}
    use_posts = {}
    fetch_accounts = []
    nothing_new = []
    for account in accounts:
        if account in timed_out:
            decisions[account] = 'timeout'
            continue
        enable_feed, enable_stories = flags.get(account, (True, False))
        if not enable_feed:
            # Story-only accounts still need the story actor. LastRun moves
            # when that pass finishes, not here.
            decisions[account] = 'stories' if enable_stories else 'skip'
            if not enable_stories:
                nothing_new.append(account)
            continue
        if not profile_first_enabled():
            decisions[account] = 'fetch'
            fetch_accounts.append(account)
            continue
        profile = profiles.get(account)
        if profile is None:
            # Actor returned nothing for this username. Unsure: fetch posts.
            decisions[account] = 'fetch'
            fetch_accounts.append(account)
            continue
        action, posts = decide_from_profile(profile, _cutoff_ts(account))
        decisions[account] = action
        if action == 'skip':
            # A quiet feed can still have stories. Those accounts stay in
            # the work list so the story pass runs before LastRun moves.
            if enable_stories:
                decisions[account] = 'stories'
            else:
                nothing_new.append(account)
        elif action == 'use':
            use_posts[account] = posts
        else:
            fetch_accounts.append(account)

    post_items = {}
    with phase('post_fetch'):
        with_cutoff, without = _split_fetch_accounts(fetch_accounts)
        batches = list(batched(with_cutoff, batch_size()))
        batches.extend(batched(without, batch_size()))
        if batches:
            found, failed = _run_batches(
                client,
                'apify/instagram-post-scraper',
                batches,
                _post_input,
            )
            post_items.update(found)
            for account in failed:
                timed_out.add(account)
                decisions[account] = 'timeout'

    if nothing_new:
        add_count('nothing_new', len(nothing_new))
        logger.info(
            '[NOTHING_NEW] %s accounts had no posts newer than LastRun',
            len(nothing_new),
        )
        log_step_completed(
            '[NOTHING_NEW] %s accounts had no posts newer than LastRun'
            % len(nothing_new)
        )
        for account in nothing_new:
            if account in timed_out:
                continue
            update_last_run(account)
            from .scraper import log_sub_completion, log_sub_progress
            log_sub_progress(account, exec_id)
            log_sub_completion(account, exec_id, 0)

    for account in accounts:
        if decisions.get(account) == 'timeout':
            logger.error(
                '[APIFY_TIMEOUT] account=%s LastRun not advanced', account,
            )
            log_sub_failure(account, exec_id)

    work = []
    for account in accounts:
        action = decisions.get(account)
        if action in ('timeout', 'skip'):
            continue
        if action == 'use':
            items = use_posts.get(account) or []
        elif action == 'stories':
            items = []
        else:
            items = post_items.get(account) or []
        real, _missing = _real_posts(items)
        if real:
            add_count('accounts_with_new_posts')
        work.append(account)

    def run_one(account):
        action = decisions.get(account)
        if action == 'use':
            items = use_posts.get(account) or []
        elif action == 'stories':
            items = []
        else:
            items = post_items.get(account) or []
        try:
            return _process_account(
                account, items, profiles.get(account), flags, exec_id, headers,
                images_to_upload, locations_for.get(account), client,
            )
        except Exception as exc:
            logger.error('[SCRAPE] account %s failed: %s', account, exc)
            log_sub_failure(account, exec_id)
            return 0

    saved = map_workers(scrape_concurrency(), run_one, work)
    return sum(saved or 0 for saved in saved)
