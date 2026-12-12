"""Re-apply ingest hide rules to events already in the database.

post_ingest filters run while a post is read. Rows saved before a rule
existed stay public. The scrape finish path calls this so the same rules
run again on stored rows.

Captions and the extractor's metro verdict are not stored. Caption-only
matches cannot be rechecked; do not invent a caption. Other-metro drops
only an explicit OTHER verdict, so a stored city string alone never hides
a row (neighbourhood names would otherwise disappear). Recurrence is not
stored either: explicit cadence language on the title or offering is the
stored stand-in for the ingest skip that keeps a real series listed.
"""
import logging

from django.db.models import Q

from event.dedupe import is_sentinel_date
from event.models import Event

from .post_ingest import (
    _text_has_explicit_cadence,
    _text_looks_like_photographer_past_night_recap,
    _text_looks_like_recap,
    _text_looks_like_rich_past_lookback,
    _text_looks_like_venue_vibe,
)

logger = logging.getLogger('django')


def _stored_text(event):
    return " ".join(
        str(part) for part in (event.name, event.offering) if part)


def _has_lineup(event):
    return bool(event.artist or event.opener or event.host)


def _has_ticket_cta(event):
    return bool(event.ticket_link or event.link_in_bio or event.rsvp_required)


def _has_clock(event):
    return bool(event.start_time)


def _stored_cadence(event):
    return (_text_has_explicit_cadence(event.name)
            or _text_has_explicit_cadence(event.offering))


def hide_reason(event):
    """Why this stored row should stop listing, or None to leave it.

    Uses the same predicates as post_ingest. Text checks read the title and
    offering, the caption-like fields a row already has.
    """
    if event.is_event is False:
        return None

    start_real = event.start_date and not is_sentinel_date(event.start_date)
    end_real = event.end_date and not is_sentinel_date(event.end_date)
    if not start_real and not end_real:
        return 'nodate'

    text = _stored_text(event)

    # Venue vibe: hollow atmosphere shells, even when a series label was set.
    if (_text_looks_like_venue_vibe(event.name)
            or _text_looks_like_venue_vibe(event.offering)):
        if not _has_lineup(event) and not _has_clock(event):
            return 'vibe'

    # Recap paths skip a timed night, and skip a row whose stored text still
    # states cadence (recurrence itself is not a stored field).
    if _has_clock(event) or _stored_cadence(event):
        return None

    if (_text_looks_like_rich_past_lookback(event.name)
            or _text_looks_like_rich_past_lookback(event.offering)
            or _text_looks_like_rich_past_lookback(text)):
        if _has_ticket_cta(event):
            return None
        return 'rich-recap'

    if (_text_looks_like_photographer_past_night_recap(event.name)
            or _text_looks_like_photographer_past_night_recap(event.offering)
            or _text_looks_like_photographer_past_night_recap(text)):
        if _has_ticket_cta(event):
            return None
        return 'photo-recap'

    if _has_lineup(event):
        return None
    if (_text_looks_like_recap(event.name)
            or _text_looks_like_recap(event.offering)):
        return 'recap'
    return None


def apply_stored_ingest_filters():
    """Hide stored rows the current ingest rules would hide. Returns the count."""
    hidden = 0
    rows = (Event.objects
            .filter(Q(is_event=True) | Q(is_event__isnull=True))
            .select_related('venue'))
    # Materialize first: updating while a SQLite cursor is open can skip rows.
    for event in list(rows):
        reason = hide_reason(event)
        if not reason:
            continue
        event.is_event = False
        event.save(update_fields=['is_event'])
        hidden += 1
        logger.info(
            "[SCRAPE-END] hid event %s (%r) as %s from stored fields",
            event.id, event.name, reason)
    logger.info("[SCRAPE-END] hid %s stored rows", hidden)
    return hidden
