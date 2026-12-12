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


def read_public_caption(url):
    """Read one public Instagram caption. None when the page has none.

    A plain GET of the post URL. No login, no OpenAI, no Apify.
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

    # Recap paths skip a timed night, and skip a row whose caption or stored
    # text still states cadence (recurrence itself is not a stored field).
    if _has_clock(event) or _has_cadence(event, caption):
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


def _caption_for(event, cache):
    url = event.orig_link
    safe = _public_instagram_url(url)
    if not safe:
        logger.info(
            "[SCRAPE-END] event %s has no public Instagram URL; caption missing",
            event.id)
        return None
    if safe not in cache:
        cache[safe] = read_public_caption(safe)
    caption = cache[safe]
    if not caption:
        logger.info(
            "[SCRAPE-END] event %s caption could not be read from %s; leaving the row",
            event.id, safe)
    return caption


def apply_stored_ingest_filters():
    """Hide stored rows the current ingest rules would hide. Returns the count."""
    hidden = 0
    floor = feed_visibility_floor(timezone.now())
    rows = (Event.objects
            .filter(Q(is_event=True) | Q(is_event__isnull=True))
            .select_related('venue'))
    # Materialize first: updating while a SQLite cursor is open can skip rows.
    caption_cache = {}
    for event in list(rows):
        caption = None
        if _still_listed(event, floor):
            caption = _caption_for(event, caption_cache)
        reason = hide_reason(event, caption=caption)
        if not reason:
            continue
        event.is_event = False
        event.save(update_fields=['is_event'])
        hidden += 1
        logger.info(
            "[SCRAPE-END] hid event %s (%r) as %s",
            event.id, event.name, reason)
    logger.info("[SCRAPE-END] hid %s stored rows", hidden)
    return hidden
