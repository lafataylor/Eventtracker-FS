"""Post-level ingestion for the manual add-by-URL path (Ticket 2, phase C).

The manual path (`create_event_from_instagram_link`) previously took only
`post_data["displayUrl"]` — one image — and never checked `type == "Sidecar"`,
so pasting a carousel URL could only ever produce a single event. The batch
path split carousels but then labelled each slide independently, so a slide
listing several events still collapsed into one.

This module does it once, correctly, for both callers:
  1. collect EVERY slide image of the post,
  2. mirror each to Firebase (Instagram CDN URLs expire, and the stored
     orig_thumb has to keep working),
  3. run structured-output vision over the slides (long carousels in
     chunks of about 5, labels kept global),
  4. return one API payload per extracted event, carrying shortcode +
     source_slide_index so ingestion can upsert on source_key.

`slide_image_urls` is pure and unit-tested; the rest is I/O orchestration.
"""

import logging
import os
import re
import unicodedata

from .city_registry import BUILTIN_ALIASES, served_metro_areas

logger = logging.getLogger('django')

# Per-slide network budget for the request path. The scraper's
# @retry(stop_after_attempt(5), wait_fixed(15)) downloader is built for a
# background cron; across 20 carousel slides its worst case is many minutes,
# while the frontend's axios client gives up at 30s.
SLIDE_DOWNLOAD_TIMEOUT = 8


def accept_hosted_url(value):
    """The uploader (saveImage / the Firebase fn) returns the HTTP response
    BODY, which is truthy even for an error page. Only a URL-shaped string may
    be treated as a hosted image URL — anything else would be sent to the
    vision API as an image or stored as orig_thumb. One rule, used by every
    upload loop, so the two ingestion paths can't drift."""
    return value.strip() if isinstance(value, str) and value.strip().startswith('http') else None


def fast_download(url, save_path, timeout=SLIDE_DOWNLOAD_TIMEOUT):
    """Single-attempt slide download, bounded so a request can't hang.

    Raises on failure; mirror_slides skips that slide and keeps the rest.
    """
    from .media_fetch import media_get

    # Same IPv4 CDN path as the nightly scraper. Add-by-URL runs on the
    # same production host, which has no IPv6 route. 2026-12-27.
    response = media_get(url, timeout=timeout)
    response.raise_for_status()
    with open(save_path, 'wb') as handle:
        handle.write(response.content)


def slide_image_urls(post_data):
    """Every image URL of an Apify Instagram post, in slide order.

    Handles the shapes the actor returns:
      * Sidecar (carousel): `images` (URL list) and/or `childPosts` (per-slide
        objects). childPosts is preferred when present because it carries
        per-slide metadata; `images` is the fallback the old scraper used.
      * Image / Video / story-normalised items: a single `displayUrl`.
    Falls back to displayUrl so a malformed carousel still yields one image
    rather than nothing.
    """
    if not isinstance(post_data, dict):
        return []

    urls = []
    for child in post_data.get('childPosts') or []:
        if isinstance(child, dict):
            url = child.get('displayUrl') or child.get('imageUrl')
            if url:
                urls.append(url)

    if not urls:
        for image in post_data.get('images') or []:
            if isinstance(image, str):
                urls.append(image)
            elif isinstance(image, dict):
                url = image.get('url') or image.get('displayUrl')
                if url:
                    urls.append(url)

    if not urls:
        display = post_data.get('displayUrl')
        if display:
            urls.append(display)

    # De-duplicate while preserving slide order.
    seen, ordered = set(), []
    for url in urls:
        if url not in seen:
            seen.add(url)
            ordered.append(url)
    return ordered


import re

# Same pattern migration 0010 uses to backfill shortcodes, so a URL parsed here
# yields the identical shortcode that path produces.
_POST_RE = re.compile(r'/(?:p|reel|tv)/([^/?#]+)')
_STORY_RE = re.compile(r'/stories/[^/]+/(\d+)')


def post_shortcode(post_data):
    """The post's Instagram shortcode under any of the actor's key spellings."""
    if not isinstance(post_data, dict):
        return None
    return (post_data.get('shortCode') or post_data.get('shortcode')
            or post_data.get('code') or None)


def split_child_shortcode(filename):
    """Split the scraper's per-image key into (shortcode, slide_index).

    process_post names carousel slides "{shortcode}__{idx}" (and single-image
    posts just "{shortcode}"), but that identity was only ever used for local
    filenames — it never reached the database, which is why re-scrapes could
    not be deduplicated. Returning it lets the batch path send shortcode +
    sourceSlideIndex so AdminEvent.post upserts instead of inserting.

    Shortcodes themselves can contain "__" (e.g. "DC2LX__qOJ3"), so only a
    trailing all-digit segment counts as a slide index.
    """
    if not filename:
        return None, None
    parent, sep, tail = str(filename).rpartition('__')
    if sep and parent and tail.isdigit():
        return parent, int(tail)
    return str(filename), None


def shortcode_from_url(url):
    """Parse a shortcode out of an Instagram URL.

    Must strip query strings and fragments: share links carry `?igsh=...`, and
    a naive split on '/' would fold that into the shortcode, producing a
    different source_key every time and defeating the upsert.
    """
    if not url:
        return None
    story = _STORY_RE.search(url)
    if story:
        return f'story_{story.group(1)}'[:100]
    post = _POST_RE.search(url)
    return post.group(1)[:100] if post else None


def mirror_slides(urls, *, exec_id, user, output_file_path, downloader, uploader,
                  limit=20):
    """Download each slide and mirror it to durable storage.

    Returns (durable_urls, original_urls) for the slides that succeeded. A slide
    that fails is skipped rather than aborting the post — partial extraction
    beats none. `limit` matches Instagram's 20-slide carousel maximum.

    Callers on a request path should pass a downloader WITHOUT long retries:
    the scraper's retry(5, wait 15s) across 20 slides can block a worker for
    tens of minutes, far past the frontend's 30s timeout.

    A uuid is mixed into the temp path because the caller's name is only
    second-resolution — two concurrent manual adds in the same second would
    otherwise overwrite each other's slide files.
    """
    import uuid
    run_id = uuid.uuid4().hex[:8]

    durable, real_indexes = [], []
    for index, url in enumerate(urls[:limit]):
        local_path = f"/tmp/{output_file_path}_{run_id}_{index}.jpg"
        try:
            downloader(url, local_path)
            hosted = uploader(exec_id, user, f"{output_file_path}_{run_id}_{index}",
                              local_path, url)
            accepted = accept_hosted_url(hosted)
            if accepted:
                durable.append(accepted)
                real_indexes.append(index)
            else:
                logger.warning("[CAROUSEL] upload for slide %s of %s returned "
                               "non-URL (%r)", index, output_file_path,
                               str(hosted)[:120])
        except Exception as exc:  # noqa: BLE001 — one bad slide must not kill the post
            logger.warning("[CAROUSEL] slide %s mirror failed for %s: %s",
                           index, output_file_path, exc)
        finally:
            try:
                if os.path.exists(local_path):
                    os.remove(local_path)
            except OSError:
                pass
    # real_indexes[i] is the ORIGINAL slide number of durable[i]. Callers must
    # remap the model's shown-index back through it before persisting, or a
    # single failed slide shifts every source_key and re-ingest duplicates.
    return durable, real_indexes


def _fallback_thumb_slide(n_slides, reserved):
    """Pick an unused upload for a roundup event whose slide was cleared.

    Middle slides first, then the cover, then the last slide. Sharing one
    fallback URL would collapse distinct titles in the public series feed.
    """
    reserved = set(reserved or [])
    order = list(range(1, max(1, n_slides - 1)))
    if n_slides >= 1:
        order.append(0)
    if n_slides >= 2:
        order.append(n_slides - 1)
    seen = set()
    for index in order:
        if index in seen or not (0 <= index < n_slides):
            continue
        seen.add(index)
        if index not in reserved:
            return index
    return 0 if n_slides else None


def build_payloads(extraction, *, shortcode, post_link, slide_urls,
                   for_location=None, poster=None, real_slide_indexes=None,
                   caption=None, poster_display_name=None,
                   poster_business_category=None):
    """Map a PostExtraction to AdminEvent.post payloads, one per event.

    Each payload carries shortcode + sourceSlideIndex + sourceOrdinal, from
    which AdminEvent.post derives the positional source_key — except for the
    named events of a multi-event post, which carry an explicit content-derived
    source_key (see the loop below and event/ingest.py). Either way the server
    upserts on that key, so re-scrapes update in place instead of inserting
    duplicates.

    real_slide_indexes: mirror_slides' second return value. The model indexes
    the images it was SHOWN; a slide that failed to mirror is absent from that
    list, so the shown-index must be translated back to the true slide number
    BEFORE it is folded into source_key — otherwise one flaky upload shifts
    every key and the next ingest of the post inserts duplicates. The remap
    lives HERE, not in callers: a caller-side copy already diverged once and
    broke the manual add path with a NameError.

    caption: Instagram caption for the post. Used by the recap/lookback
    safety net (event 101143), the venue-vibe demote (jupiter.cdmx /
    2026-12-02), and artist-handle caption matching (LAF-152); optional so
    older callers stay compatible.

    poster_display_name / poster_business_category: optional Instagram profile
    cues for venue-account fallback at AdminEvent.post (LAF-152). Not required.
    """
    from .extraction import expand_recurring, to_api_payload

    # Recurring series keep ONE seed night (2026-12-10): expand_recurring is
    # a no-op for weekly/biweekly/monthly. Cadence may still be marked on the
    # ExtractedEvent; we do not mint clone ordinals.
    #
    # The ordinal is assigned HERE, per slide, before any caller filters the
    # list. It is part of source_key ({shortcode}__{slide}__{ordinal}), so it
    # must be identical no matter which path ingests the post — the manual
    # path drops non-event payloads before POSTing while the nightly path
    # keeps them, and a server-side arrival-order counter would give the same
    # event two different keys across those paths.
    from event.ingest import content_source_key

    payloads = []
    per_slide_counter = {}
    # Demote hollow venue-vibe shells BEFORE expand so a wrongly labeled
    # weekly seed cannot mint ~12 public cards from an atmosphere promo.
    seed_events = _demote_venue_vibe_shells(
        extraction.events, shortcode, caption=caption)
    # Collapse "see you next week" / "next Wednesday" false series before
    # expand (2026-12-09 / walkgoodla event 93047; owner 2026-12-10:
    # next-week language is not weekly cadence — cancel or not).
    seed_events = _collapse_next_week_false_series(
        seed_events, shortcode, caption=caption)
    # Collapse one-shot "This Friday 10/9" / "Friday Oct 9th" false series
    # before expand (2026-12-09 / bouge.la event 89352) — a single dated
    # night is not monthly/weekly cadence unless the same post also says
    # every/monthly.
    seed_events = _collapse_oneshot_dated_false_series(
        seed_events, shortcode, caption=caption)
    expanded = list(expand_recurring(seed_events))
    # Identity for MULTI-event posts is content-derived (normalised title +
    # date), not positional. The extractor does not return a roundup's events
    # in a stable order or count: re-extracting "This week at RENATE" gave 4
    # of 9 events, renamed, on a different slide, so ordinal 0 pointed at a
    # different event and the manual refresh overwrote one event with another
    # (2026-08-27). Single-event posts and nameless events keep the positional
    # key, which is stable for them and the only identity they have. So does a
    # single RECURRING series seed: expand keeps one night (2026-12-10), and
    # keying on a model-inferred anchor date would still risk drift duplicates.
    # Decision is made on the EXTRACTED events, not the post-expand list.
    multi_event = len(extraction.events) > 1
    # A roundup caption names several nights. Free on one line must not
    # mark every event in the post (owner 2026-12-28).
    shared_caption = (
        getattr(extraction, "post_type", None) == "roundup" and multi_event)
    # Keep payloads aligned with the events that survived slide-index checks —
    # metro / nodate filters zip the two lists and a length mismatch would
    # pair thumbs with the wrong rows.
    kept_expanded = []
    n_slides = len(slide_urls)
    # 2026-12-12 DgycaOejo0N: a cleared index used to store no image rather
    # than a cover collage. 2026-12-17 DhCBAQ7nsUY: that left orig_thumb=None
    # and blank grey boxes after verification cleared both picks. A saved
    # event now keeps a fallback upload from the same post. 2026-12-20: if
    # assignment kept slide 0 because that image is the flyer, store it.
    multi_roundup = (
        getattr(extraction, "post_type", None) == "roundup"
        and multi_event and n_slides >= 2)
    reserved_slides = set()
    if multi_roundup:
        for event in expanded:
            slide = event.source_slide_index
            if slide is not None and 0 <= int(slide) < n_slides:
                reserved_slides.add(int(slide))
    for event in expanded:
        slide = event.source_slide_index
        # 2026-12-01: never fall back to slide_urls[0] for a bad index — that
        # silently wired the wrong flyer onto an otherwise-good event (LAF-119,
        # la_freebies DgWEe8mI4Ez). Out-of-range / negative → drop. Null index
        # on a single-image post still uses the first image. Duplicate indices
        # stay allowed (multi-event on one real flyer; recurring expansion
        # copies the seed index). Verification may already have split a false
        # share before this loop.
        if slide is not None and not (0 <= int(slide) < n_slides):
            logger.info(
                "[SLIDE] %s: dropping %r with out-of-range "
                "source_slide_index=%r (n_slides=%d)",
                shortcode, event.event_name, slide, n_slides)
            continue
        real_slide = slide
        if (real_slide_indexes is not None and slide is not None
                and 0 <= int(slide) < len(real_slide_indexes)):
            real_slide = real_slide_indexes[int(slide)]
        slide_key = 0 if slide is None else int(slide)
        ordinal = per_slide_counter.get(slide_key, 0)
        per_slide_counter[slide_key] = ordinal + 1
        if slide is not None:
            image_url = slide_urls[int(slide)]
        elif multi_roundup:
            fallback = _fallback_thumb_slide(n_slides, reserved_slides)
            if fallback is not None:
                reserved_slides.add(fallback)
                image_url = slide_urls[fallback]
            else:
                image_url = slide_urls[0] if slide_urls else None
        else:
            image_url = slide_urls[0] if slide_urls else None
        payloads.append(to_api_payload(
            event,
            shortcode=shortcode,
            slide_index=real_slide,
            ordinal=ordinal,
            post_link=post_link,
            image_url=image_url,
            for_location=for_location,
            poster=poster,
            caption=caption,
            poster_display_name=poster_display_name,
            poster_business_category=poster_business_category,
            shared_caption=shared_caption,
            # A recurring series keeps positional keys even inside a roundup:
            # its rows are expanded in code from one seed (recurrence is
            # preserved on each copy), so their ordinals are stable and a
            # date-hashed key would turn a one-day anchor drift into N rows.
            source_key=(content_source_key(shortcode, event.event_name,
                                           event.start_date, event.start_time,
                                           ordinal=ordinal)
                        if multi_event and not event.recurrence else None),
        ))
        kept_expanded.append(event)
    # Metro first: it drops rows and needs isEvent intact to know which are
    # listings. The no-date rule then hides among the survivors.
    kept = _drop_other_metro_events(payloads, kept_expanded, shortcode)
    # Identity, not equality: two payloads can be equal dicts, and `in`
    # would then keep the event of a DROPPED payload and shift every
    # later payload onto the wrong event.
    kept_ids = {id(pl) for pl in kept}
    kept_events = [ev for pl, ev in zip(payloads, kept_expanded) if id(pl) in kept_ids]
    dated = _hide_undated_events(kept, kept_events, shortcode)
    return _hide_recap_lookbacks(dated, kept_events, shortcode, caption=caption)


def _hide_undated_events(payloads, events, shortcode):
    """An extracted event with neither a start nor an end date is stored as
    not-an-event.

    Owner rule (2026-09-18): "if something doesn't have a start or end date,
    it should not make it through, this is a new problem". It was new: the
    old scraper refused to save anything missing 11 or more fields, so a row
    with nothing but a picture never existed; the structured path saved 75
    such rows as events in two weeks, and the admin list showed them as blank
    rows. Hidden rather than dropped: the payload still reaches the server so
    the post counts as processed (not re-billed), the row is still there if
    the post is re-read with a date, and purge_past_events removes it after
    90 days like every other non-event.

    Jan 1 is the same class of missing date (2026-12-01 / event 82441): the
    extractor's forced fallback, already treated as undated by purge/dedupe
    (is_sentinel_date; thousands of production rows). A start or end that is
    only that sentinel does not keep the row on the public list.
    """
    from .extraction import _is_sentinel_mmddyyyy

    for payload, event in zip(payloads, events):
        if not payload.get("isEvent"):
            continue
        start = getattr(event, "start_date", None)
        end = getattr(event, "end_date", None)
        start_real = start and not _is_sentinel_mmddyyyy(start)
        end_real = end and not _is_sentinel_mmddyyyy(end)
        if start_real or end_real:
            continue
        logger.info(
            "[NODATE] %s: %r has no real start or end date "
            "(start=%r end=%r); stored as not an event",
            shortcode, getattr(event, "event_name", None), start, end)
        payload["isEvent"] = False
    return payloads


# Venue recap / lookback markers (2026-12-01 / event 101143). Matched against
# the Instagram caption and the extracted title. Kept tight so a quiet
# "Saturday. Doors open." announcement is not hidden.
_RECAP_LOOKBACK_RE = re.compile(
    r"\b("
    r"leftovers?|lookbacks?|recaps?|throwbacks?|aftermovies?|"
    r"photo\s*dumps?|weekend\s+wrap|"
    r"last\s+night|last\s+weekend|"
    r"thanks?\s+for\s+(coming|an\s+amazing)|"
    r"what\s+a\s+(night|weekend)"
    r")\b",
    re.IGNORECASE,
)

# Rich past-gratitude lookbacks (2026-12-10 / event 103791). These document
# nights that already happened and often name every guest — the hollow-shell
# artists escape must NOT keep them. Kept separate + tighter than
# leftovers/photo-dump so a real "Photo Dump Night" lineup still lists.
_RICH_PAST_LOOKBACK_RE = re.compile(
    r"("
    r"\bmade\s+history\b|"
    r"\b(?:deep|so\s+much|endless)\s+gratitude\b|"
    r"\b(?:an?\s+)?honor\s+to\s+witness\b|"
    r"\bwitness(?:ed|ing)?\s+history\b|"
    r"\bgraced\b.{0,60}\bpresence\b|"
    r"\bwho\s+graced\b|"
    r"\bthree\s+extraordinary\s+nights\b"
    r")",
    re.IGNORECASE,
)

# Venue vibe / atmosphere promo markers (2026-12-02 / jupiter.cdmx). Day-of-
# week atmosphere language is NOT weekly cadence. Kept tight so a real
# "every Saturday — DJ X" flyer still expands.
_WEEKDAY = (
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bados?|domingos?"
)
_VENUE_VIBE_RE = re.compile(
    r"("
    r"\bhow\s+our\s+(?:" + _WEEKDAY + r")s?\s+are\b|"
    r"\bthis\s+is\s+how\s+our\b|"
    r"\bdays?\s+that\s+call\s+for\b|"
    r"\b(?:our|the)\s+(?:weekend\s+)?vibes?\b|"
    r"\bvenue\s+vibe\b|"
    r"\batmosphere\s+(?:promo|shot|photo|post)\b|"
    r"\bas[ií]\s+son\s+nuestr[oa]s\b|"
    r"\bc[oó]mo\s+son\s+nuestr[oa]s\b"
    r")",
    re.IGNORECASE,
)


def _text_looks_like_recap(value):
    return bool(value and _RECAP_LOOKBACK_RE.search(str(value)))


def _text_looks_like_rich_past_lookback(value):
    return bool(value and _RICH_PAST_LOOKBACK_RE.search(str(value)))


# Photographer past-night recaps (2026-12-11 / event 104253). Blue Note LA
# posted a live-band photo captioned "Katalyst gave Blue Note LA a holiday
# party… 📸". None of leftovers/recap/made-history matched, and the named
# artist escaped the hollow path. Require BOTH a photo-credit marker AND
# past-tense performance language so a promo shot of a night still to
# attend ("this Saturday… 📸") still lists.
_PHOTO_CREDIT_RE = re.compile(
    r"("
    r"📸|📷|"
    r"\bimages?\s*&\s*words\b|"
    r"\bphotos?\s*(?:by|:)\b|"
    r"\bshot\s+by\b|"
    r"\bphotography\s+by\b"
    r")",
    re.IGNORECASE,
)
_PAST_NIGHT_PERFORMANCE_RE = re.compile(
    r"("
    r"\bgave\b.{0,100}\b(?:a\s+|the\s+)?(?:holiday\s+)?"
    r"(?:party|show|night|set|performance)\b|"
    r"\bclosed\s+out\b|"
    r"\btook\s+(?:us|the\s+audience)\s+on\b"
    r")",
    re.IGNORECASE | re.DOTALL,
)


def _text_looks_like_photographer_past_night_recap(value):
    if not value:
        return False
    text = str(value)
    return bool(
        _PHOTO_CREDIT_RE.search(text)
        and _PAST_NIGHT_PERFORMANCE_RE.search(text))


def _text_looks_like_venue_vibe(value):
    return bool(value and _VENUE_VIBE_RE.search(str(value)))


# Rich past-show recaps (2026-12-17 / run 580, sofarsoundsla DhCBAQ7nsUY,
# events 105299 and 105300). The 12-slide Winter Series carousel named The
# Aces, Saburnia, and DJ Merbear at Hollywood Distillery in past tense, and
# the model turned "Thursday" into start_date 2026-12-17 with no clock.
# Hollow leftovers/photo-dump markers stay lineup-gated so "Photo Dump Night"
# and a bare "recap" party title still list. These phrases are a finished
# show even when artists, title, and venue are filled.
_PAST_SHOW_RECAP_RE = re.compile(
    r"("
    r"\blast\s+(?:night|weekend)\b|"
    r"\blast\s+week\b(?!\s+of\b)|"
    r"\blast\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b"
    r"(?!\s+of\s+(?:the|each)\s+month)|"
    r"\bthis\s+past\s+(?:night|weekend|week|" + _WEEKDAY + r")\b|"
    r"\bthank\s+you\s+for\s+(?:coming|being\s+there|making\s+it(?:\s+out)?)\b|"
    r"\bthanks\s+for\s+coming\b|"
    r"\bthanks?\s+to\s+everyone\b|"
    r"\bforever\s+on\s+replay\b|"
    r"\bsent\s+it\s+on\s+(?:a\s+)?(?:" + _WEEKDAY + r")\b|"
    r"\bwhat\s+a\s+(?:night|show|weekend)\b|"
    r"\bwas\s+magic(?:al)?\b|"
    r"\b(?:night|show|evening|set)\s+was\s+(?:magic(?:al)?|incredible|"
    r"unforgettable|amazing|beautiful|everything|insane|wild|perfect|special)\b|"
    r"\b(?:recap|lookback|throwback)\s+(?:of|from|to)\b|"
    r"\bphoto\s*dumps?\s+from\b"
    r")",
    re.IGNORECASE,
)


def _text_looks_like_past_show_recap(value):
    return bool(value and _PAST_SHOW_RECAP_RE.search(str(value)))


# Explicit every/weekly/monthly cadence (shared by next-week + one-shot
# collapses). Plural weekdays ("Wednesdays") and "every …" count; a lone
# "next Wednesday" does not.
_EXPLICIT_CADENCE_RE = re.compile(
    r"("
    r"\bevery\s+(?:other\s+)?(?:" + _WEEKDAY + r"|week|month|noche|soir)\b|"
    r"\b(?:weekly|biweekly|bi-weekly|fortnightly|monthly|semanal)\b|"
    r"\bcada\s+(?:" + _WEEKDAY + r")\b|"
    r"\btodos?\s+los\s+(?:" + _WEEKDAY + r")\b|"
    r"\b(?:mondays|tuesdays|wednesdays|thursdays|fridays|saturdays|sundays)\b|"
    r"\b(?:first|second|third|fourth|last)\s+(?:" + _WEEKDAY + r")s?\b"
    r")",
    re.IGNORECASE,
)

# Next-week / next-weekday makeup language (2026-12-09 walkgoodla 93047;
# owner 2026-12-10: not cancel-specific). "see you next week", "catch y'all
# next Wednesday", "next Friday" pointer = ONE upcoming occurrence, not a
# weekly series — unless the same post also states every/weekly cadence.
_NEXT_WEEK_OCCURRENCE_RE = re.compile(
    r"("
    r"\b(?:see\s+(?:you|ya|y'?all)|catch\s+(?:you|ya|y'?all|us)|"
    r"join\s+us|we'?ll\s+(?:see|catch)|see\s+y'?all)\s+"
    r"next\s+(?:week|(?:" + _WEEKDAY + r"))\b|"
    r"\bnext\s+(?:week|(?:" + _WEEKDAY + r"))\b|"
    r"\bla\s+pr[oó]xima\s+semana\b|"
    r"\bel\s+pr[oó]ximo\s+(?:" + _WEEKDAY + r")\b|"
    r"\bpr[oó]xim[oa]\s+(?:" + _WEEKDAY + r"|semana)\b"
    r")",
    re.IGNORECASE,
)


def _text_has_explicit_cadence(value):
    return bool(value and _EXPLICIT_CADENCE_RE.search(str(value)))


# Real repeating-series language. Bare "last Thursday" is a past night
# (DhCBAQ7nsUY), not "Last Sundays" / "every Thursday" / "Throwback
# Thursdays". _EXPLICIT_CADENCE_RE still treats "last Thursday" as cadence
# for the next-week collapse; this narrower check is what decides whether
# a past-show recap may stay listed.
_SERIES_CADENCE_RE = re.compile(
    r"("
    r"\bevery\s+(?:other\s+)?(?:" + _WEEKDAY + r"|week|month|noche|soir)\b|"
    r"\b(?:weekly|biweekly|bi-weekly|fortnightly|monthly|semanal)\b|"
    r"\bcada\s+(?:" + _WEEKDAY + r")\b|"
    r"\btodos?\s+los\s+(?:" + _WEEKDAY + r")\b|"
    r"\b(?:mondays|tuesdays|wednesdays|thursdays|fridays|saturdays|sundays)\b|"
    r"\b(?:first|second|third|fourth)\s+(?:" + _WEEKDAY + r")s?\b|"
    r"\b(?:first|second|third|fourth|last)\s+(?:" + _WEEKDAY + r")s\b|"
    r"\blast\s+(?:" + _WEEKDAY + r")\s+of\s+(?:the|each)\s+month\b"
    r")",
    re.IGNORECASE,
)


def _text_has_series_cadence(value):
    return bool(value and _SERIES_CADENCE_RE.search(str(value)))


def _text_looks_like_next_week_occurrence(value):
    return bool(value and _NEXT_WEEK_OCCURRENCE_RE.search(str(value)))


# One-shot dated night markers (2026-12-09 / bouge.la event 89352). A caption
# that names ONE calendar night ("This Friday 10/9", "Friday Oct 9th") is a
# single listing — "we're back" / "another night" is NOT monthly cadence.
_MONTH_NAME = (
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|"
    r"nov(?:ember)?|dec(?:ember)?"
)
_ONESHOT_DATED_NIGHT_RE = re.compile(
    r"("
    r"\bthis\s+(?:" + _WEEKDAY + r")\s+\d{1,2}[/-]\d{1,2}\b|"
    r"\b(?:" + _WEEKDAY + r")\s+\d{1,2}[/-]\d{1,2}\b|"
    r"\b(?:" + _WEEKDAY + r")\s+(?:" + _MONTH_NAME + r")\.?\s+"
    r"\d{1,2}(?:st|nd|rd|th)?\b|"
    r"\b\d{1,2}[/-]\d{1,2}\s*[,:]?\s*this\s+(?:" + _WEEKDAY + r")\b"
    r")",
    re.IGNORECASE,
)


def _text_looks_like_oneshot_dated_night(value):
    return bool(value and _ONESHOT_DATED_NIGHT_RE.search(str(value)))


def _collapse_oneshot_dated_false_series(events, shortcode, caption=None):
    """Clear false monthly/weekly recurrence on one-shot dated-night posts.

    Owner case (2026-12-09 / https://lafaslist.com/event/share/89352/):
    bouge.la SOULSTICE flyer printed Friday Oct 9th; caption said
    "This Friday 10/9… we're back … another night" with no every/monthly
    language. The model still set post_type=recurring monthly seeded at
    Oct 9, and expand_recurring minted Nov/Dec/Jan clones — share 89352
    was ordinal 2 = Dec 9.

    Safety net (prompt is the primary fix): when the caption looks like a
    one-shot dated night AND the post text lacks explicit every/monthly
    cadence, clear recurrence fields so expand_recurring keeps ONE seed
    card. Real series that name this Friday's date AND still say every
    month / every Friday keep expanding.
    """
    caption_oneshot = _text_looks_like_oneshot_dated_night(caption)
    caption_cadence = _text_has_explicit_cadence(caption)
    collapsed = []
    for event in events:
        name = getattr(event, "event_name", None)
        offering = getattr(event, "offerings", None)
        if isinstance(offering, list):
            offering = " ".join(str(x) for x in offering if x)
        blob = " ".join(
            str(part) for part in (caption, name, offering) if part)
        if caption_cadence or _text_has_explicit_cadence(blob):
            collapsed.append(event)
            continue
        if not (caption_oneshot
                or _text_looks_like_oneshot_dated_night(name)
                or _text_looks_like_oneshot_dated_night(offering)):
            collapsed.append(event)
            continue
        if not getattr(event, "recurrence", None):
            collapsed.append(event)
            continue
        logger.info(
            "[ONESHOT] %s: %r looks like a one-shot dated night without "
            "explicit cadence; clearing recurrence so expand keeps one card",
            shortcode, name)
        collapsed.append(event.model_copy(update={
            "recurrence": None,
            "recurrence_until": None,
            "recurrence_ordinal": None,
            "recurrence_weekday": None,
        }))
    return collapsed


def _collapse_next_week_false_series(events, shortcode, caption=None):
    """Clear false weekly recurrence on next-week / next-weekday posts.

    Owner case (2026-12-09 / https://lafaslist.com/event/share/93047/):
    WalkGood rain-cancel flyer printed WED OCT 21ST + CANCELLED; caption
    said "we'll catch y'all next Wednesday" with no every/weekly language.
    The model still set post_type=recurring weekly seeded at Oct 28, and
    expand_recurring minted ~12 cards — share 93047 was ordinal 6 = Dec 9.

    Owner correction (2026-12-10): this is NOT cancel-specific. "see you
    next week" / "catch y'all next Wednesday" is ONE upcoming occurrence,
    cancel or not. Cancel/rainout language alone is not the trigger.

    Safety net (prompt is the primary fix): when the caption or title has
    next-week / next-weekday makeup language AND the post text lacks
    explicit every/weekly cadence, clear recurrence fields so
    expand_recurring keeps ONE seed card. Real series that also say
    "every Wednesday" keep expanding.
    """
    caption_next = _text_looks_like_next_week_occurrence(caption)
    caption_cadence = _text_has_explicit_cadence(caption)
    collapsed = []
    for event in events:
        name = getattr(event, "event_name", None)
        offering = getattr(event, "offerings", None)
        if isinstance(offering, list):
            offering = " ".join(str(x) for x in offering if x)
        blob = " ".join(
            str(part) for part in (caption, name, offering) if part)
        if caption_cadence or _text_has_explicit_cadence(blob):
            collapsed.append(event)
            continue
        if not (caption_next
                or _text_looks_like_next_week_occurrence(name)
                or _text_looks_like_next_week_occurrence(offering)):
            collapsed.append(event)
            continue
        if not getattr(event, "recurrence", None):
            collapsed.append(event)
            continue
        logger.info(
            "[NEXT-WEEK] %s: %r looks like next-week / next-weekday "
            "without explicit cadence; clearing recurrence so expand "
            "keeps one card",
            shortcode, name)
        collapsed.append(event.model_copy(update={
            "recurrence": None,
            "recurrence_until": None,
            "recurrence_ordinal": None,
            "recurrence_weekday": None,
        }))
    return collapsed


def _demote_venue_vibe_shells(events, shortcode, caption=None):
    """Clear hollow venue-vibe shells before recurring expansion.

    Owner case (2026-12-02 / jupiter.cdmx): drummer atmosphere photo captioned
    "There are days that call for live music, this is how our Saturdays
    are…". No named show / flyer date. The model can still treat "Saturdays"
    as weekly cadence and expand_recurring would mint ~12 cards. The
    recap/lookback hide skips rows that still carry recurrence, so vibe
    shells need this earlier pass.

    When the caption or title looks like a vibe/atmosphere promo AND the
    row has no lineup and no start_time, force is_event=false and clear
    recurrence fields. Real Saturday series with a named act or a clock
    still expand. Prompt remains the primary fix; this is the safety net.
    """
    caption_is_vibe = _text_looks_like_venue_vibe(caption)
    demoted = []
    for event in events:
        name = getattr(event, "event_name", None)
        if not (caption_is_vibe or _text_looks_like_venue_vibe(name)):
            demoted.append(event)
            continue
        if (getattr(event, "artists", None)
                or getattr(event, "openers", None)
                or getattr(event, "hosts", None)):
            demoted.append(event)
            continue
        if getattr(event, "start_time", None):
            demoted.append(event)
            continue
        logger.info(
            "[VIBE] %s: %r looks like a venue vibe/atmosphere promo "
            "(caption_vibe=%s); stored as not an event, recurrence cleared",
            shortcode, name, caption_is_vibe)
        demoted.append(event.model_copy(update={
            "is_event": False,
            "recurrence": None,
            "recurrence_until": None,
            "recurrence_ordinal": None,
            "recurrence_weekday": None,
        }))
    return demoted


def _hide_recap_lookbacks(payloads, events, shortcode, caption=None):
    """Hide venue-recap / lookback rows so they never list publicly.

    Owner case (2026-12-01 / https://lafaslist.com/event/share/101143/):
    Sound Nightclub posted an atmosphere photo captioned "Thanksgiving
    leftovers". The model still set is_event=true and invented Dec 1 with
    null name/artists/time. The undated rule did not fire because Dec 1 is
    a real calendar day.

    Hollow path (101143): caption/title matches weak recap/lookback markers
    AND no lineup AND no start_time AND no recurrence → not-an-event.

    Rich past-gratitude path (2026-12-10 /
    https://lafaslist.com/event/share/103791/): caption matches strong
    past-lookback markers ("made history", "deep gratitude", "honor to
    witness", "graced … presence") AND no start_time AND no ticket CTA
    (ticket_link / link_in_bio / rsvp_required) AND no recurrence →
    not-an-event EVEN when artists are filled. Real upcoming nights that
    keep a clock or ticket link still list; weak "photo dump" + lineup
    without rich-gratitude language still lists (precision).

    Photographer past-night path (2026-12-11 /
    https://lafaslist.com/event/share/104253/): caption has a photo credit
    AND past-tense performance language ("gave … a holiday party",
    "closed out") AND no start_time AND no ticket CTA AND no recurrence →
    not-an-event EVEN when artists are filled. Same scrape-day date
    invention as 103791; the live-band photo is not a flyer.

    Past-show path (2026-12-17 / run 580, sofarsoundsla DhCBAQ7nsUY,
    events 105299 and 105300): the caption was "Forever on replay…
    Thanks to everyone to sent it on a Thursday… dream lineup…
    Captured by…". That, and the same class of past tense ("last
    Thursday", "thank you for coming", "what a night", "was magic"),
    hides the row even when artists, title, and venue are filled, and even when the
    model turned the weekday into a date or a weekly recurrence. Runs
    before the recurrence/clock skips for that reason. A clock, a ticket
    CTA, or real series language ("Throwback Thursdays", "every Friday")
    keeps that row, so a mixed carousel's upcoming slide still lists and
    a mixed caption that also announces a timed show is not dropped.
    Per slide: the shared caption marks every row, and an event whose own
    title is the recap is hidden on its own. The sibling with a clock or
    ticket line is left alone.

    Hidden, not dropped, so the post still counts as processed.
    """
    caption_is_recap = _text_looks_like_recap(caption)
    caption_is_rich = _text_looks_like_rich_past_lookback(caption)
    caption_is_photo_recap = _text_looks_like_photographer_past_night_recap(
        caption)
    caption_is_past_show = _text_looks_like_past_show_recap(caption)
    caption_is_series = _text_has_series_cadence(caption)
    for payload, event in zip(payloads, events):
        if not payload.get("isEvent"):
            continue
        name = getattr(event, "event_name", None)
        past_show = (
            caption_is_past_show or _text_looks_like_past_show_recap(name))
        series = caption_is_series or _text_has_series_cadence(name)
        if past_show and not series:
            if (getattr(event, "start_time", None)
                    or getattr(event, "ticket_link", None)
                    or getattr(event, "link_in_bio", False)
                    or getattr(event, "rsvp_required", False)):
                pass
            else:
                logger.info(
                    "[RECAP] %s: %r looks like a past-show recap "
                    "(caption_past_show=%s); stored as not an event",
                    shortcode, name, caption_is_past_show)
                payload["isEvent"] = False
                continue
        if getattr(event, "recurrence", None):
            continue
        if getattr(event, "start_time", None):
            continue
        has_lineup = bool(
            getattr(event, "artists", None)
            or getattr(event, "openers", None)
            or getattr(event, "hosts", None))
        # Rich past-gratitude: hide even with a named lineup, but keep rows
        # that still look sellable (tickets / link-in-bio / RSVP).
        if caption_is_rich or _text_looks_like_rich_past_lookback(name):
            if (getattr(event, "ticket_link", None)
                    or getattr(event, "link_in_bio", False)
                    or getattr(event, "rsvp_required", False)):
                continue
            logger.info(
                "[RECAP] %s: %r looks like a rich past-gratitude lookback "
                "(caption_rich=%s); stored as not an event",
                shortcode, name, caption_is_rich)
            payload["isEvent"] = False
            continue
        if (caption_is_photo_recap
                or _text_looks_like_photographer_past_night_recap(name)):
            if (getattr(event, "ticket_link", None)
                    or getattr(event, "link_in_bio", False)
                    or getattr(event, "rsvp_required", False)):
                continue
            logger.info(
                "[RECAP] %s: %r looks like a photographer past-night recap "
                "(caption_photo_recap=%s); stored as not an event",
                shortcode, name, caption_is_photo_recap)
            payload["isEvent"] = False
            continue
        # Hollow shell: weak recap markers only hide when there is no lineup.
        if has_lineup:
            continue
        if not (caption_is_recap or _text_looks_like_recap(name)):
            continue
        logger.info(
            "[RECAP] %s: %r looks like a venue recap/lookback "
            "(caption_recap=%s); stored as not an event",
            shortcode, name, caption_is_recap)
        payload["isEvent"] = False
    return payloads


def _drop_other_metro_events(payloads, events, shortcode):
    """Drop event rows the extractor placed in a metro the site does not serve.

    Owner rule (2026-09-01): "when one post grabs events from a whole tour with
    other cities I would like to just drop them unless they are cities that are
    currently on my list", i.e. Berlin, Bali, Los Angeles, Mexico City.

    Only an explicit OTHER drops a row. UNKNOWN, a missing field (older
    extractions replayed through this path) and every served metro are kept:
    measured on 14 days of production rows, deciding on the city STRING instead
    would have deleted ~146 real events whose city is a neighbourhood
    (Roma Norte, Neukoelln, Seminyak, Hollywood), so this fails open by design.

    Non-event payloads are never dropped: they carry no listing but they are
    what marks a post as processed, and dropping them would re-bill the same
    post to OpenAI every night.

    Filtering happens AFTER build_payloads assigned ordinals, so the surviving
    rows keep the same source_key they would have had — both ingestion paths
    stay in agreement and a re-scrape still upserts instead of duplicating.
    """
    kept = []
    for payload, event in zip(payloads, events):
        if payload.get("isEvent") and getattr(event, "metro", None) == "OTHER":
            city = getattr(event, "city", None)
            state = getattr(event, "state", None)
            area_metro = served_metro_for(city) or served_metro_for(state)
            if area_metro:
                logger.info(
                    "[METRO] keeping %s event %r (city=%r) - the model said "
                    "OTHER but that is a known %s area", shortcode,
                    event.event_name, event.city, area_metro)
                kept.append(payload)
                continue
            # An OTHER with no location at all is not evidence. The prompt
            # tells the model to answer UNKNOWN when the location is absent,
            # so this combination is a broken verdict, and nothing in the row
            # can corroborate it. On 2026-09-08 it cost seven real events from
            # ONE holzmarkt_25 roundup - a Berlin venue on the Spree, titles
            # like 'SPREEMARKT X GEORGIAN CULTURE' and 'Jubiläumskonzert' -
            # leaving that post with nothing. Tour stops, the case this filter
            # exists for, do name their cities (Hamburg, Melbourne, Sydney):
            # 22 of the 30 real drops carried one, and those still drop.
            if not (names_a_place(city) or names_a_place(state)):
                logger.info(
                    "[METRO] keeping %s event %r - the model said OTHER but "
                    "gave no location to corroborate it (city=%r)", shortcode,
                    event.event_name, city)
                kept.append(payload)
                continue
            logger.info(
                "[METRO] dropping %s event %r (city=%r) - outside the served "
                "cities", shortcode, event.event_name, event.city)
            continue
        kept.append(payload)
    return kept


# Code-level safety net under the metro classifier. Aliases live in
# city_registry (builtins + admin ServedCity rows). 2026-12-04: LAF-141 so a
# New city… in Manage Accounts feeds this filter without another hardwire.
# A wrong alias can only keep an event (fail open), never hide one.
# Back-compat for tests/imports that still read the constant.
SERVED_METRO_AREAS = BUILTIN_ALIASES

# Aliases this short match only the WHOLE normalized string ("la" must not
# match "La Paz"); longer ones may also appear as a whole phrase inside it
# ("Colonia Roma Norte", "Uluwatu, Bali").
_SHORT_ALIAS_LEN = 3


def _normalize_place(value):
    """casefold, strip accents, collapse punctuation; keep non-Latin letters.

    2026-12-04 LAF-156: [^a-z0-9]+ emptied kanji/kana aliases (渋谷 → ''), so
    listed local-script names never matched. Latin path unchanged (accents
    stripped). NFKC first so fullwidth forms fold; no romaji↔kana converter.
    """
    text = unicodedata.normalize("NFKC", str(value))
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.casefold()
    out = []
    for ch in text:
        if ch.isalnum():
            out.append(ch)
        else:
            out.append(" ")
    return re.sub(r"\s+", " ", "".join(out)).strip()


# What the model writes into a free-text city field when the flyer does not
# say where the event is. These are truthy strings, so testing the raw value
# would treat them as a location and let the row be dropped - the same loss as
# an empty city, just harder to see.
_PLACEHOLDER_PLACES = frozenset({
    "", "tba", "tbd", "tba tbd", "na", "n a", "none", "null", "nil",
    "unknown", "unspecified", "not specified", "not stated", "not listed",
    "undisclosed", "secret", "secret location", "location tba",
    "venue tba", "to be announced", "to be confirmed", "various",
})


def names_a_place(value):
    """True when the free-text value actually names somewhere."""
    return _normalize_place(value) not in _PLACEHOLDER_PLACES if value else False


def served_metro_for(place):
    """The served metro whose known areas the free-text place names, or None."""
    if not place:
        return None
    text = _normalize_place(place)
    if not text:
        return None
    padded = f" {text} "
    for metro, aliases in served_metro_areas().items():
        for alias in aliases:
            norm = _normalize_place(alias)
            if text == norm:
                return metro
            if len(norm) > _SHORT_ALIAS_LEN and f" {norm} " in padded:
                return metro
    return None


def group_slides_by_post(images_for_account):
    """Group an account's scraped images back into posts.

    The batch scraper flattens a post's carousel into separate entries keyed
    "{shortcode}__{idx}" and then labels each one independently — which is why
    a slide listing several events collapses into one, and why one event shown
    across several slides can become several events.

    Grouping prefers the entry's `link`, which process_post sets to the real
    parent post URL. Filename parsing is only the fallback: an Instagram
    shortcode may itself end in "__<digits>" (the alphabet includes digits and
    underscores), and splitting on that would merge two unrelated posts into a
    single vision call.

    Returns {shortcode: [(filename, image_dict, slide_index), ...]} with each
    post's slides in slide order, so the caller can run ONE extraction over the
    whole post the way the manual add-by-URL path does.
    """
    grouped = {}
    for filename, image in (images_for_account or {}).items():
        parsed, slide = split_child_shortcode(filename)
        from_link = shortcode_from_url((image or {}).get('link'))
        shortcode = from_link or parsed
        if not shortcode:
            continue
        grouped.setdefault(shortcode, []).append((filename, image, slide))
    for slides in grouped.values():
        # None (single-image post) sorts before real slide indexes.
        slides.sort(key=lambda entry: (entry[2] is not None, entry[2] or 0))
    return grouped
