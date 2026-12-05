"""Neighborhood alias suggestions via Places API (New) (LAF-141, 2026-12-04).

Uses the same GOOGLE_MAPS_API_KEY as /admin/geocode/. Text Search + Autocomplete
(New) only — no Places JS. Inject `session`/`api_key` in tests so nothing hits
Google. Never log the API key.

Yield notes (2026-12-04): Autocomplete (New) returns at most five predictions
per call; sparse Text Search is common for large metros (Tokyo live Suggest
once returned ~6 chips). We (1) run several area-worded Text Search queries
including wards/suburbs, (2) page Text Search via nextPageToken (field mask
must request it; max ~60 per query), (3) Autocomplete with both `(regions)`
and neighborhood/sublocality types, (4) letter-prefix Autocomplete biased to
the pin for dense coverage, and (5) keep a looser area-oriented type filter.
OSM Overpass (gazetteer_suggest) fills admin wards/cities when Places is thin.
"""
from __future__ import annotations

import logging
import os
import re
import time

import requests

logger = logging.getLogger('django')

PLACES_TEXT_SEARCH_URL = 'https://places.googleapis.com/v1/places:searchText'
PLACES_AUTOCOMPLETE_URL = 'https://places.googleapis.com/v1/places:autocomplete'

# nextPageToken must be in the mask or Google omits it and pagination never runs.
_TEXT_FIELD_MASK = (
    'places.displayName,places.types,places.formattedAddress,nextPageToken'
)
_AUTOCOMPLETE_FIELD_MASK = (
    'suggestions.placePrediction.placeId,'
    'suggestions.placePrediction.text,'
    'suggestions.placePrediction.structuredFormat,'
    'suggestions.placePrediction.types'
)

# Table C collection: neighborhoods, postal codes, and other area divisions.
# Autocomplete allows either this alone or up to five concrete primary types.
_AUTOCOMPLETE_REGION_TYPES = ('(regions)',)

_ALIAS_TYPE_HINTS = frozenset({
    'neighborhood',
    'sublocality',
    'sublocality_level_1',
    'sublocality_level_2',
    'sublocality_level_3',
    'sublocality_level_4',
    'sublocality_level_5',
    'colloquial_area',
    'political',
    'locality',
    'postal_town',
    'administrative_area_level_2',
    'administrative_area_level_3',
    'administrative_area_level_4',
    'administrative_area_level_5',
    'geocode',
})

# Clear non-area results we never want as flyer aliases.
_SKIP_TYPE_HINTS = frozenset({
    'postal_code',
    'plus_code',
    'route',
    'street_address',
    'premise',
    'subpremise',
    'intersection',
})

_DEFAULT_RADIUS_M = 40000.0
_PAGE_SIZE = 20
# Text Search (New) hard-caps ~60 results across pages (3 × pageSize 20).
_MAX_TEXT_PAGES = 3

# Several wordings: one query often returns overlapping / sparse sets.
# Include ward/suburb phrasings — Tokyo-scale metros rarely fill "boroughs".
_TEXT_QUERY_TEMPLATES = (
    'neighborhoods in %s',
    'districts in %s',
    'boroughs in %s',
    'wards in %s',
    'suburbs of %s',
    'areas in %s',
)

# Autocomplete is capped at five suggestions per request — vary the input.
_AUTOCOMPLETE_INPUT_TEMPLATES = (
    '%s',
    'neighborhoods in %s',
    'districts in %s',
    'wards in %s',
    'boroughs in %s',
    '%s area',
)

# Concrete Table A/B types (max five). Prefer neighborhoods over (regions),
# which for large metros mostly returns nearby cities (Akiruno, Kiyose, …).
_AUTOCOMPLETE_AREA_TYPES = (
    'neighborhood',
    'sublocality',
    'sublocality_level_1',
    'locality',
    'administrative_area_level_3',
)

# Letter-prefix Autocomplete: 5 hits × 26 letters fills neighborhood gaps when
# Text Search is sparse (Tokyo live Suggest returned ~6 before this).
_AUTOCOMPLETE_PREFIX_CHARS = tuple('abcdefghijklmnopqrstuvwxyz')

# No fixed alias-count cap (150 used to stop after "enough"; merge with OSM's
# old 400 then landed near ~500 — owner 2026-12-04: keep 100–200+ freely).
# Wall-clock only: leave headroom under the FE's 120s Suggest timeout while
# OSM runs in parallel. Early return is partial results, not a truncated N.
_PLACES_WALL_CLOCK_SEC = 90.0


def _normalize_label(value):
    text = re.sub(r'\s+', ' ', str(value or '').strip())
    return text


def _label_key(value):
    return _normalize_label(value).casefold()


def _looks_like_postal_or_plus_code(value):
    compact = re.sub(r'[\s-]', '', _normalize_label(value))
    if not compact:
        return False
    # US ZIP / short numeric postcodes / plus-codes-ish blobs.
    if re.fullmatch(r'\d{4,6}([A-Za-z]{2})?', compact):
        return True
    if re.fullmatch(r'[A-Z0-9]{4,}\+[A-Z0-9]{2,}', compact, flags=re.I):
        return True
    return False


def _maps_api_key(explicit=None):
    if explicit is not None:
        return explicit
    return os.getenv('GOOGLE_MAPS_API_KEY') or ''


def _circle_bias(lat, lng, radius=_DEFAULT_RADIUS_M):
    if lat is None or lng is None:
        return None
    try:
        radius_m = float(radius) if radius is not None else _DEFAULT_RADIUS_M
        if radius_m <= 0:
            radius_m = _DEFAULT_RADIUS_M
        return {
            'circle': {
                'center': {
                    'latitude': float(lat),
                    'longitude': float(lng),
                },
                'radius': radius_m,
            }
        }
    except (TypeError, ValueError):
        return None


def _headers(api_key, field_mask):
    return {
        'Content-Type': 'application/json',
        'X-Goog-Api-Key': api_key,
        'X-Goog-FieldMask': field_mask,
    }


def _types_look_like_alias(types):
    """Keep area-ish places; drop clear POIs / codes. Empty types stay (weak)."""
    type_set = set(types or [])
    if not type_set:
        return True
    if type_set & _ALIAS_TYPE_HINTS:
        return True
    if type_set & _SKIP_TYPE_HINTS:
        return False
    # Skip obvious businesses / POIs when typed and not also political/geocode.
    if (
        ('establishment' in type_set or 'point_of_interest' in type_set)
        and 'political' not in type_set
        and 'geocode' not in type_set
    ):
        return False
    # Ambiguous geo hits from neighborhood-worded queries — keep.
    return True


def _add_suggestion(bucket, seen, label, city_key):
    name = _normalize_label(label)
    if not name:
        return
    if _looks_like_postal_or_plus_code(name):
        return
    key = _label_key(name)
    if not key or key == city_key or key in seen:
        return
    # Drop "Neighborhood in City" style duplicates that just restate the city.
    if city_key and key.endswith(' ' + city_key):
        short = name.rsplit(',', 1)[0].strip()
        if _label_key(short) == city_key:
            return
    seen.add(key)
    bucket.append(name)


def _names_from_text_search(payload, city_key):
    out = []
    seen = set()
    for place in (payload or {}).get('places') or []:
        types = place.get('types') or []
        if not _types_look_like_alias(types):
            continue
        display = ((place.get('displayName') or {}).get('text')
                   or place.get('formattedAddress')
                   or '')
        _add_suggestion(out, seen, display.split(',')[0], city_key)
    return out


def _names_from_autocomplete(payload, city_key):
    out = []
    seen = set()
    for row in (payload or {}).get('suggestions') or []:
        pred = row.get('placePrediction') or {}
        types = pred.get('types') or []
        if not _types_look_like_alias(types):
            continue
        structured = pred.get('structuredFormat') or {}
        main = ((structured.get('mainText') or {}).get('text')
                or '')
        full = ((pred.get('text') or {}).get('text') or '')
        label = main or (full.split(',')[0] if full else '')
        _add_suggestion(out, seen, label, city_key)
    return out


def _post_json(session, url, api_key, field_mask, body, timeout=12):
    response = session.post(
        url,
        headers=_headers(api_key, field_mask),
        json=body,
        timeout=timeout,
    )
    if response.status_code >= 400:
        # Never include request headers (key) in logs.
        logger.warning(
            'Places API HTTP %s for %s: %s',
            response.status_code,
            url.rsplit('/', 1)[-1],
            (response.text or '')[:300],
        )
        response.raise_for_status()
    return response.json()


def _text_search_pages(
        session, api_key, text_query, bias, errors=None, language_code=None):
    """Yield Text Search payloads, following nextPageToken up to _MAX_TEXT_PAGES.

    Soft-fails a page on transport/HTTP error (log + stop that query) so one
    bad page does not wipe earlier Places chips. Appends the exception to
    ``errors`` when provided. Optional ``language_code`` asks Google for
    display names in that language (LAF-157 local-script Suggest pass).
    """
    body = {
        'textQuery': text_query,
        'pageSize': _PAGE_SIZE,
    }
    if language_code:
        body['languageCode'] = language_code
    if bias:
        body['locationBias'] = bias
    page_token = None
    for _ in range(_MAX_TEXT_PAGES):
        page_body = dict(body)
        if page_token:
            page_body['pageToken'] = page_token
        try:
            payload = _post_json(
                session,
                PLACES_TEXT_SEARCH_URL,
                api_key,
                _TEXT_FIELD_MASK,
                page_body,
            )
        except (requests.RequestException, ValueError, TypeError) as exc:
            logger.warning(
                'Places Text Search soft-fail for %r: %s',
                text_query,
                exc,
            )
            if errors is not None:
                errors.append(exc)
            return
        yield payload
        page_token = (payload or {}).get('nextPageToken') or ''
        if not page_token:
            break


# Local-script Places pass (LAF-157): Text Search only — skip the heavy
# letter-prefix Autocomplete rounds. Runs in parallel with the default pass;
# shorter wall clock so Regenerate stays under the FE timeout.
_LOCAL_SCRIPT_PLACES_WALL_CLOCK_SEC = 45.0


def suggest_neighborhood_aliases(
    city_name,
    *,
    lat=None,
    lng=None,
    radius_m=None,
    api_key=None,
    session=None,
    language_code=None,
    text_search_only=False,
):
    """Return neighborhood / district name strings for a city.

    Empty list when the key is missing or Google returns nothing — callers
    treat that as "no suggestions", not an error. Individual Places HTTP
    failures soft-fail so partial chips survive (Tokyo live Suggest after
    #132 could burn the FE 30s timeout and surface as "unavailable"). Raises
    only when every attempt failed and nothing was collected, so the view can
    still pair with OSM.

    ``radius_m`` biases Text Search / Autocomplete (default ~25 mi / 40 km). Setup
    only — never call from ingest. Phase 3: optional ServedCity coverage
    radius replaces the hard default when provided.

    ``language_code`` (e.g. ``ja``) asks Places for display names in that
    language so Suggest can fill local scripts from trusted Google labels
    (LAF-157). ``text_search_only`` skips Autocomplete — used for the parallel
    local-script pass to keep cost/latency down.
    """
    name = _normalize_label(city_name)
    if not name:
        return []
    key = _maps_api_key(api_key)
    if not key:
        logger.warning('Places suggest skipped: GOOGLE_MAPS_API_KEY unset')
        return []

    city_key = _label_key(name)
    own_session = session is None
    session = session or requests.Session()
    bias_radius = (
        _DEFAULT_RADIUS_M if radius_m is None else radius_m
    )
    bias = _circle_bias(lat, lng, bias_radius)
    collected = []
    seen = set()
    errors = []
    wall = (
        _LOCAL_SCRIPT_PLACES_WALL_CLOCK_SEC
        if (language_code or text_search_only)
        else _PLACES_WALL_CLOCK_SEC
    )
    deadline = time.monotonic() + wall

    def _timed_out():
        return time.monotonic() >= deadline

    try:
        for template in _TEXT_QUERY_TEMPLATES:
            if _timed_out():
                break
            text_query = template % name
            for text_payload in _text_search_pages(
                    session, key, text_query, bias, errors=errors,
                    language_code=language_code):
                for label in _names_from_text_search(text_payload, city_key):
                    _add_suggestion(collected, seen, label, city_key)
                if _timed_out():
                    break

        if text_search_only:
            if not collected and errors:
                raise errors[-1]
            return collected

        # Autocomplete fills named sublocalities Text Search misses.
        # 1) Phrased inputs with (regions) — still catches nearby municipalities.
        # 2) Same phrased inputs with neighborhood/sublocality types.
        # 3) Letter-prefix + area types — high yield for dense metros.
        # Stop only on wall-clock so Regenerate stays under the FE suggest
        # timeout (OSM runs in parallel for wards/cities) — never a fixed N.
        auto_rounds = []
        for template in _AUTOCOMPLETE_INPUT_TEMPLATES:
            auto_rounds.append(
                (template % name, list(_AUTOCOMPLETE_REGION_TYPES))
            )
            auto_rounds.append(
                (template % name, list(_AUTOCOMPLETE_AREA_TYPES))
            )
        for ch in _AUTOCOMPLETE_PREFIX_CHARS:
            auto_rounds.append((ch, list(_AUTOCOMPLETE_AREA_TYPES)))

        for input_text, primary_types in auto_rounds:
            if _timed_out():
                break
            auto_body = {
                'input': input_text,
                'includedPrimaryTypes': primary_types,
            }
            if language_code:
                auto_body['languageCode'] = language_code
            if bias:
                auto_body['locationBias'] = bias
            try:
                auto_payload = _post_json(
                    session,
                    PLACES_AUTOCOMPLETE_URL,
                    key,
                    _AUTOCOMPLETE_FIELD_MASK,
                    auto_body,
                )
            except (requests.RequestException, ValueError, TypeError) as exc:
                logger.warning(
                    'Places Autocomplete soft-fail for %r: %s',
                    input_text,
                    exc,
                )
                errors.append(exc)
                continue
            for label in _names_from_autocomplete(auto_payload, city_key):
                _add_suggestion(collected, seen, label, city_key)
    finally:
        if own_session:
            session.close()

    if not collected and errors:
        raise errors[-1]
    return collected
