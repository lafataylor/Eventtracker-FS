"""Re-apply ingest hide rules to events already in the database.

post_ingest filters run while a post is read. Rows saved before a rule
existed stay public. The scrape finish path calls this so the same rules
run again on stored rows.

Captions are not stored. For a row that is still public, the pass reads
the caption from the stored Instagram URL with a public page request.
It does not call OpenAI or Apify. If that page does not return a caption,
the row stays listed and the miss is logged. The extractor metro verdict
is also not stored, so a city string alone never hides a row. Recurrence
is not stored either: explicit cadence language on the caption, title, or
offering is the stored stand-in for the ingest skip that keeps a real
series listed.
"""
import html
import logging
import re
from urllib.parse import urlparse

import requests
from django.db.models import Q
from django.utils import timezone

from event.dedupe import is_sentinel_date
from event.models import Event
from event.views import feed_visibility_floor

from .post_ingest import (
    _text_has_explicit_cadence,
    _text_has_series_cadence,
    _text_looks_like_past_show_recap,
    _text_looks_like_photographer_past_night_recap,
    _text_looks_like_recap,
    _text_looks_like_rich_past_lookback,
    _text_looks_like_venue_vibe,
)

logger = logging.getLogger('django')

# Public Instagram pages are large; the caption sits in the head meta tags.
CAPTION_READ_TIMEOUT = 8
# Instagram wraps the caption in quotes after the like/comment preamble.
_QUOTED_CAPTION_RE = re.compile(r':\s*"(.*)"\s*\.?\s*$', re.DOTALL)
_INSTAGRAM_HOSTS = frozenset({'instagram.com', 'www.instagram.com'})
_POST_PATH_RE = re.compile(r'/(?:p|reel|tv)/[^/?#]+')


def _og_description(page_html):
    """og:description content, found by scanning tags. Linear on a large page.

    A dotted regex over the whole Instagram document backtracked for minutes
    on the live post HTML (2026-12-11), so this walks meta tags instead.
    """
    lower = page_html.lower()
    start = 0
    while True:
        idx = lower.find('<meta', start)
        if idx < 0:
            return None
        end = page_html.find('>', idx)
        if end < 0:
            return None
        tag = page_html[idx:end]
        start = end + 1
        if 'og:description' not in tag.lower():
            continue
        marker = 'content='
        at = tag.lower().find(marker)
        if at < 0:
            continue
        rest = tag[at + len(marker):].lstrip()
        if not rest or rest[0] not in '"\'':
            continue
        quote = rest[0]
        close = rest.find(quote, 1)
        if close < 0:
            continue
        return rest[1:close]
    return None


def caption_from_public_html(page_html):
    """Caption text from a public Instagram page, or None if it is missing."""
    if not page_html:
        return None
    raw = _og_description(page_html)
    if raw is None:
        return None
    text = html.unescape(raw)
    quoted = _QUOTED_CAPTION_RE.search(text)
    if not quoted:
        return None
    caption = quoted.group(1).strip()
    return caption or None


def _public_instagram_url(url):
    if not url:
        return None
    parsed = urlparse(str(url).strip())
    if parsed.scheme not in ('http', 'https'):
        return None
    host = (parsed.hostname or '').lower()
    if host not in _INSTAGRAM_HOSTS:
        return None
    if not _POST_PATH_RE.search(parsed.path or ''):
        return None
    return parsed._replace(query='', fragment='').geturl()


def read_public_caption(url, rate_state=None):
    """Read one public Instagram caption. None when the page has none.

    A plain GET of the post URL. No login, no OpenAI, no Apify.

    rate_state, when passed, counts consecutive HTTP 429s. After
    SCRAPE_END_429_STOP of them (default 3) it sets rate_state['stop']
    and the caller ends the pass. A 200 resets the streak. Run 575 kept
    reading through 429s for about five minutes.
    """
    safe = _public_instagram_url(url)
    if not safe:
        return None
    try:
        response = requests.get(
            safe,
            timeout=CAPTION_READ_TIMEOUT,
            headers={'User-Agent': 'Mozilla/5.0 (compatible; lafaslist-caption/1.0)'},
            allow_redirects=True,
        )
        if response.status_code == 429:
            if rate_state is not None:
                rate_state['n'] = rate_state.get('n', 0) + 1
                from .scrape_speed import end_filter_429_stop
                limit = end_filter_429_stop()
                logger.warning(
                    "[SCRAPE-END] HTTP 429 for %s (%s consecutive)",
                    safe, rate_state['n'],
                )
                if limit and rate_state['n'] >= limit:
                    rate_state['stop'] = True
                    logger.warning(
                        "[SCRAPE-END] stopping Instagram caption checks after "
                        "%s consecutive HTTP 429s",
                        rate_state['n'],
                    )
            return None
        if rate_state is not None:
            rate_state['n'] = 0
        response.raise_for_status()
    except requests.RequestException as exc:
        logger.info("[SCRAPE-END] caption read failed for %s: %s", safe, exc)
        return None
    final_host = (urlparse(response.url).hostname or '').lower()
    if final_host not in _INSTAGRAM_HOSTS:
        logger.info(
            "[SCRAPE-END] caption read left Instagram for %s -> %s",
            safe, response.url)
        return None
    return caption_from_public_html(response.text)


def _stored_text(event):
    return " ".join(
        str(part) for part in (event.name, event.offering) if part)


def _has_lineup(event):
    return bool(event.artist or event.opener or event.host)


def _has_ticket_cta(event):
    return bool(event.ticket_link or event.link_in_bio or event.rsvp_required)


def _has_clock(event):
    return bool(event.start_time)


def _has_cadence(event, caption=None):
    return (_text_has_explicit_cadence(caption)
            or _text_has_explicit_cadence(event.name)
            or _text_has_explicit_cadence(event.offering))


def _has_series_cadence(event, caption=None):
    """Repeating-series language. Bare 'last Thursday' does not count."""
    return (_text_has_series_cadence(caption)
            or _text_has_series_cadence(event.name)
            or _text_has_series_cadence(event.offering))


def _still_listed(event, floor):
    if event.is_event is False or event.suppressed or event.is_duplicate:
        return False
    if event.start_date is None and event.end_date is None:
        return True
    if event.start_date and event.start_date >= floor:
        return True
    if event.end_date and event.end_date >= floor:
        return True
    return False


def hide_reason(event, caption=None):
    """Why this stored row should stop listing, or None to leave it.

    Uses the same predicates as post_ingest. Caption is the public-page
    text when the row does not store one. Title and offering are checked
    too, because those fields are already on the row.
    """
    if event.is_event is False:
        return None

    start_real = event.start_date and not is_sentinel_date(event.start_date)
    end_real = event.end_date and not is_sentinel_date(event.end_date)
    if not start_real and not end_real:
        return 'nodate'

    # Venue vibe: hollow atmosphere shells, even when a series label was set.
    if (_text_looks_like_venue_vibe(caption)
            or _text_looks_like_venue_vibe(event.name)
            or _text_looks_like_venue_vibe(event.offering)):
        if not _has_lineup(event) and not _has_clock(event):
            return 'vibe'

    # A timed night is a listing. A past-show recap is not, even when the
    # caption's "last Thursday" also matches the broad cadence regex
    # (2026-12-17, DhCBAQ7nsUY). Real series language (Throwback Thursdays,
    # every Friday) still keeps the row.
    if _has_clock(event):
        return None

    past_show = (
        _text_looks_like_past_show_recap(caption)
        or _text_looks_like_past_show_recap(event.name)
        or _text_looks_like_past_show_recap(event.offering))
    if (past_show and not _has_series_cadence(event, caption)
            and not _has_ticket_cta(event)):
        return 'past-show-recap'

    # Other recap paths skip a row whose caption or stored text still
    # states cadence (recurrence itself is not a stored field).
    if _has_cadence(event, caption):
        return None

    if (_text_looks_like_rich_past_lookback(caption)
            or _text_looks_like_rich_past_lookback(event.name)
            or _text_looks_like_rich_past_lookback(event.offering)):
        if _has_ticket_cta(event):
            return None
        return 'rich-recap'

    if (_text_looks_like_photographer_past_night_recap(caption)
            or _text_looks_like_photographer_past_night_recap(event.name)
            or _text_looks_like_photographer_past_night_recap(event.offering)):
        if _has_ticket_cta(event):
            return None
        return 'photo-recap'

    if _has_lineup(event):
        return None
    if (_text_looks_like_recap(caption)
            or _text_looks_like_recap(event.name)
            or _text_looks_like_recap(event.offering)):
        return 'recap'
    return None


def _caption_for(event, cache, rate_state=None):
    url = event.orig_link
    safe = _public_instagram_url(url)
    if not safe:
        logger.info(
            "[SCRAPE-END] event %s has no public Instagram URL; caption missing",
            event.id)
        return None
    if safe not in cache:
        cache[safe] = read_public_caption(safe, rate_state=rate_state)
    caption = cache[safe]
    if not caption:
        logger.info(
            "[SCRAPE-END] event %s caption could not be read from %s; leaving the row",
            event.id, safe)
    return caption


def apply_stored_ingest_filters(exec_id=None):
    """Hide stored rows the current ingest rules would hide. Returns the count.

    Pass exec_id from the scrape that just finished. With
    SCRAPE_END_CURRENT_RUN_ONLY (default on) only that execution's rows
    are read. Calling this with no exec_id still walks every public row,
    which is what the older tests and a manual re-check do.
    SCRAPE_END_CURRENT_RUN_ONLY=false restores the full scan even when
    exec_id is passed.

    Stops after SCRAPE_END_429_STOP consecutive Instagram 429s (default 3).
    """
    hidden = 0
    floor = feed_visibility_floor(timezone.now())
    rows = (Event.objects
            .filter(Q(is_event=True) | Q(is_event__isnull=True))
            .select_related('venue'))
    if exec_id is not None:
        from .scrape_speed import end_filter_current_run_only
        if end_filter_current_run_only():
            rows = rows.filter(exec_id=exec_id)
    # Materialize first: updating while a SQLite cursor is open can skip rows.
    caption_cache = {}
    rate_state = {'n': 0, 'stop': False}
    for event in list(rows):
        if rate_state.get('stop'):
            logger.warning(
                "[SCRAPE-END] stopped early; remaining rows in this pass were not checked",
            )
            break
        caption = None
        if _still_listed(event, floor):
            caption = _caption_for(event, caption_cache, rate_state=rate_state)
        reason = hide_reason(event, caption=caption)
        if not reason:
            continue
        event.is_event = False
        event.save(update_fields=['is_event'])
        hidden += 1
        logger.info(
            "[SCRAPE-END] hid event %s (%r) as %s",
            event.id, event.name, reason)
    if rate_state.get('stop'):
        from .scrape_run_stats import add_count
        add_count('rate_limit_stops')
    logger.info("[SCRAPE-END] hid %s stored rows", hidden)
    return hidden
