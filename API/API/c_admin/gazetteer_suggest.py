"""Free gazetteer alias suggestions for New city… setup (Phase 3, 2026-12-04).

Overpass (OSM) place nodes/ways/relations inside the city's pin + coverage
radius. Setup-only — call from /admin/cities/suggest/ when the owner clicks
Suggest. Never import from post_ingest or the scraper.

Rate limits (owner must click Suggest; do not poll):
- Overpass public instances: be polite; one query per Suggest click.
- No API key required. Inject `session` in tests so nothing hits the network.
"""
from __future__ import annotations

import logging

import requests

from .places_suggest import (
    _DEFAULT_RADIUS_M,
    _add_suggestion,
    _label_key,
    _normalize_label,
)

logger = logging.getLogger('django')

OVERPASS_URL = 'https://overpass-api.de/api/interpreter'

# place=* values that behave like flyer neighborhoods / districts.
_PLACE_REGEX = (
    'neighbourhood|suburb|quarter|borough|district|city_block|'
    'town|village|hamlet|municipality'
)

# Cap so Tokyo-scale dumps do not flood the Accept UI.
_MAX_OSM_LABELS = 200

_USER_AGENT = 'LafasList-CitySetup/1.0 (setup-only; owner-gated Suggest)'


def _overpass_ql(lat, lng, radius_m):
    r = max(1, int(round(float(radius_m))))
    return (
        '[out:json][timeout:25];\n'
        '(\n'
        f'  node["place"~"{_PLACE_REGEX}"](around:{r},{lat},{lng});\n'
        f'  way["place"~"{_PLACE_REGEX}"](around:{r},{lat},{lng});\n'
        f'  relation["place"~"{_PLACE_REGEX}"](around:{r},{lat},{lng});\n'
        ');\n'
        'out tags center;\n'
    )


def _name_from_tags(tags):
    tags = tags or {}
    for key in ('name:en', 'name', 'alt_name', 'official_name'):
        value = tags.get(key)
        if value:
            # Prefer the first alt_name segment when semicolon-separated.
            return str(value).split(';', 1)[0].strip()
    return ''


def _names_from_overpass(payload, city_key):
    out = []
    seen = set()
    for element in (payload or {}).get('elements') or []:
        label = _name_from_tags(element.get('tags') or {})
        if not label:
            continue
        # Drop multi-part "Ward, City" leftovers; keep the short name.
        short = label.split(',')[0].strip()
        _add_suggestion(out, seen, short, city_key)
        if len(out) >= _MAX_OSM_LABELS:
            break
    return out


def suggest_osm_aliases(
    city_name,
    *,
    lat=None,
    lng=None,
    radius_m=None,
    session=None,
    overpass_url=None,
):
    """Return OSM place names inside pin + radius.

    Empty list when lat/lng missing (cannot filter by radius) or Overpass
    returns nothing. Raises on transport/HTTP errors so the view can decide.
    """
    name = _normalize_label(city_name)
    if not name:
        return []
    if lat is None or lng is None:
        return []

    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        return []

    if radius_m is None:
        radius_m = _DEFAULT_RADIUS_M
    try:
        radius_m = float(radius_m)
    except (TypeError, ValueError):
        radius_m = _DEFAULT_RADIUS_M
    if radius_m <= 0:
        radius_m = _DEFAULT_RADIUS_M

    city_key = _label_key(name)
    own_session = session is None
    session = session or requests.Session()
    url = overpass_url or OVERPASS_URL
    body = {'data': _overpass_ql(lat_f, lng_f, radius_m)}

    try:
        response = session.post(
            url,
            data=body,
            headers={'User-Agent': _USER_AGENT},
            timeout=30,
        )
        if response.status_code >= 400:
            logger.warning(
                'Overpass HTTP %s: %s',
                response.status_code,
                (response.text or '')[:300],
            )
            response.raise_for_status()
        payload = response.json()
        return _names_from_overpass(payload, city_key)
    finally:
        if own_session:
            session.close()


def merge_alias_suggestion_lists(*lists):
    """Places-first merge; casefold / whitespace dedupe (same as Places)."""
    collected = []
    seen = set()
    for bucket in lists:
        for label in bucket or []:
            name = _normalize_label(label)
            if not name:
                continue
            key = _label_key(name)
            if not key or key in seen:
                continue
            seen.add(key)
            collected.append(name)
    return collected


def resolve_coverage_radius_m(radius_km=None, default_m=_DEFAULT_RADIUS_M):
    """Convert optional km to meters; clamp 1–200 km. None → default meters."""
    if radius_km is None or radius_km == '':
        return float(default_m)
    try:
        km = float(radius_km)
    except (TypeError, ValueError):
        return float(default_m)
    if km <= 0:
        return float(default_m)
    # Keep Suggest bias sane: tiny circles miss wards; huge ones pull neighbors.
    km = max(1.0, min(200.0, km))
    return km * 1000.0


def radius_km_from_m(radius_m):
    return round(float(radius_m) / 1000.0, 3)
