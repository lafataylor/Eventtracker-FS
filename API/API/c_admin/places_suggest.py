"""Neighborhood alias suggestions via Places API (New) (LAF-141, 2026-12-04).

Uses the same GOOGLE_MAPS_API_KEY as /admin/geocode/. Text Search + Autocomplete
(New) only — no Places JS. Inject `session`/`api_key` in tests so nothing hits
Google. Never log the API key.
"""
from __future__ import annotations

import logging
import os
import re

import requests

logger = logging.getLogger('django')

PLACES_TEXT_SEARCH_URL = 'https://places.googleapis.com/v1/places:searchText'
PLACES_AUTOCOMPLETE_URL = 'https://places.googleapis.com/v1/places:autocomplete'

# Field masks stay narrow (Pro SKU: display name + types / prediction text).
_TEXT_FIELD_MASK = 'places.displayName,places.types,places.formattedAddress'
_AUTOCOMPLETE_FIELD_MASK = (
    'suggestions.placePrediction.placeId,'
    'suggestions.placePrediction.text,'
    'suggestions.placePrediction.structuredFormat,'
    'suggestions.placePrediction.types'
)

# Table B types that make good flyer-alias seeds (Autocomplete includedPrimaryTypes).
_ALIAS_PRIMARY_TYPES = (
    'neighborhood',
    'sublocality',
    'sublocality_level_1',
    'colloquial_area',
)

_ALIAS_TYPE_HINTS = frozenset({
    'neighborhood',
    'sublocality',
    'sublocality_level_1',
    'sublocality_level_2',
    'colloquial_area',
    'political',
    'locality',
})

_DEFAULT_RADIUS_M = 40000.0
_PAGE_SIZE = 20


def _normalize_label(value):
    text = re.sub(r'\s+', ' ', str(value or '').strip())
    return text


def _label_key(value):
    return _normalize_label(value).casefold()


def _maps_api_key(explicit=None):
    if explicit is not None:
        return explicit
    return os.getenv('GOOGLE_MAPS_API_KEY') or ''


def _circle_bias(lat, lng, radius=_DEFAULT_RADIUS_M):
    if lat is None or lng is None:
        return None
    try:
        return {
            'circle': {
                'center': {
                    'latitude': float(lat),
                    'longitude': float(lng),
                },
                'radius': float(radius),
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


def _add_suggestion(bucket, seen, label, city_key):
    name = _normalize_label(label)
    if not name:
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
        types = set(place.get('types') or [])
        display = ((place.get('displayName') or {}).get('text')
                   or place.get('formattedAddress')
                   or '')
        # Prefer places that look like areas; still keep other geo results as
        # weak hints when the query was neighborhoods-in-city.
        if types and not (types & _ALIAS_TYPE_HINTS):
            # Skip obvious businesses / POIs when typed.
            if 'establishment' in types and 'political' not in types:
                continue
        _add_suggestion(out, seen, display.split(',')[0], city_key)
    return out


def _names_from_autocomplete(payload, city_key):
    out = []
    seen = set()
    for row in (payload or {}).get('suggestions') or []:
        pred = row.get('placePrediction') or {}
        types = set(pred.get('types') or [])
        if types and not (types & _ALIAS_TYPE_HINTS):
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


def suggest_neighborhood_aliases(
    city_name,
    *,
    lat=None,
    lng=None,
    api_key=None,
    session=None,
):
    """Return neighborhood / district name strings for a city.

    Empty list when the key is missing or Google returns nothing — callers
    treat that as "no suggestions", not an error. Raises on transport/HTTP
    errors so the view can decide.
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
    bias = _circle_bias(lat, lng)
    collected = []
    seen = set()

    try:
        text_body = {
            'textQuery': 'neighborhoods in %s' % name,
            'pageSize': _PAGE_SIZE,
        }
        if bias:
            text_body['locationBias'] = bias
        text_payload = _post_json(
            session,
            PLACES_TEXT_SEARCH_URL,
            key,
            _TEXT_FIELD_MASK,
            text_body,
        )
        for label in _names_from_text_search(text_payload, city_key):
            _add_suggestion(collected, seen, label, city_key)

        # Autocomplete with area types + location bias fills gaps Text Search
        # misses (named sublocalities that do not match "neighborhoods in …").
        auto_body = {
            'input': name,
            'includedPrimaryTypes': list(_ALIAS_PRIMARY_TYPES),
        }
        if bias:
            auto_body['locationBias'] = bias
        auto_payload = _post_json(
            session,
            PLACES_AUTOCOMPLETE_URL,
            key,
            _AUTOCOMPLETE_FIELD_MASK,
            auto_body,
        )
        for label in _names_from_autocomplete(auto_payload, city_key):
            _add_suggestion(collected, seen, label, city_key)
    finally:
        if own_session:
            session.close()

    return collected
