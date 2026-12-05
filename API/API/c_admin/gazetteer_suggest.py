"""Free gazetteer alias suggestions for New city… setup (Phase 3+, 2026-12-04).

Overpass (OSM) discovers administrative divisions and place names inside the
city's pin + coverage radius — no per-city hardcoded lists. Setup-only: call
from /admin/cities/suggest/ when the owner clicks Suggest. Never import from
post_ingest or the scraper.

Discovery (generalizes across metros):
- Administrative boundaries (admin_level 6–10) → wards, boroughs, cities, towns
- place=* nodes → neighbourhoods / suburbs / quarters / cities
- Name tags on each element (name / name:* / alt / official / short — any
  language) plus suffix variants (X / X-ku / X City, 区 / 市 stems) so flyer
  spelling variants show up without per-metro seeds or machine translate

Reliability (2026-12-04): public overpass-api.de often 502s at capacity; try
mirrors with short retries. Prefer node+relation queries (skip heavy ways).

Rate limits: owner must click Suggest; do not poll. Inject `session` /
`overpass_urls` in tests so nothing hits the network.
"""
from __future__ import annotations

import logging
import re
import time

import requests

from .places_suggest import (
    _DEFAULT_RADIUS_M,
    _add_suggestion,
    _label_key,
    _normalize_label,
)

logger = logging.getLogger('django')

# Primary + mirrors. First entry is the usual public instance; others cover
# capacity/timeouts (Tokyo-scale Suggest was OSM 0 when only .de returned 502).
OVERPASS_URL = 'https://overpass-api.de/api/interpreter'
OVERPASS_URLS = (
    OVERPASS_URL,
    'https://overpass.kumi.systems/api/interpreter',
    'https://overpass.openstreetmap.fr/api/interpreter',
)

# place=* values that behave like flyer neighborhoods / districts / cities.
_PLACE_REGEX = (
    'neighbourhood|suburb|quarter|borough|district|city_block|'
    'city|town|village|hamlet|municipality'
)

# No fixed alias-count cap (was 400). Owner 2026-12-04: dense metros may keep
# 100–200+ aliases; Accept UI already scrolls. Overpass query size is the
# natural bound — do not truncate for storage/UI.

_USER_AGENT = 'LafasList-CitySetup/1.0 (setup-only; owner-gated Suggest)'

# Tiny / block-level names — keep wards and neighborhoods, drop chome noise
# (ASCII "6-chome", fullwidth digits, or kanji 六丁目 / bare 丁目).
_CHOME_RE = re.compile(
    r'('
    r'\d+\s*-?\s*ch[oō]me|'
    r'[0-9０-９一二三四五六七八九十百]+\s*-?\s*ch[oō]me|'
    r'丁目'
    r')',
    re.IGNORECASE,
)

# Strip these to derive a bare stem for variant expansion.
_STEM_SUFFIX_RE = re.compile(
    r'(?:'
    r'\s+city|\s+ward|\s+borough|\s+district|\s+ku|'
    r'-ku|-shi|'
    r'区|市|郡|町|村'
    r')$',
    re.IGNORECASE,
)

# OSM name-like keys we harvest as Suggest aliases (2026-12-04 LAF-156).
# Prefer name:en / name first so ASCII stems for -ku / City stay stable;
# then every other name / alt_name / official_name / short_name (+ any
# language subtag) present on the element. Not city- or Japan-specific —
# never invent via translate; only tags OSM already carries.
_NAME_TAG_ROOTS = ('name', 'alt_name', 'official_name', 'short_name')
_NAME_TAG_PREFERRED = (
    'name:en',
    'name',
    'alt_name:en',
    'alt_name',
    'official_name:en',
    'official_name',
    'short_name:en',
    'short_name',
)


def _is_name_tag_key(key):
    key = key or ''
    for root in _NAME_TAG_ROOTS:
        if key == root or key.startswith(root + ':'):
            return True
    return False


def _name_tag_keys(tags):
    """Preferred keys first, then any other name-like keys on this element."""
    tags = tags or {}
    preferred = [k for k in _NAME_TAG_PREFERRED if k in tags]
    others = sorted(
        k for k in tags
        if _is_name_tag_key(k) and k not in _NAME_TAG_PREFERRED
    )
    return preferred + others


def _overpass_ql(lat, lng, radius_m):
    """Admin boundaries + place nodes inside radius (no ways — lighter/faster)."""
    r = max(1, int(round(float(radius_m))))
    return (
        '[out:json][timeout:60];\n'
        '(\n'
        # Wards / cities / boroughs / districts as admin polygons.
        f'  relation["boundary"="administrative"]'
        f'["admin_level"~"^[6-9]$"](around:{r},{lat},{lng});\n'
        # Neighborhoods and municipalities as place nodes.
        f'  node["place"~"{_PLACE_REGEX}"](around:{r},{lat},{lng});\n'
        ');\n'
        'out tags center;\n'
    )


def _is_chome_noise(label):
    return bool(_CHOME_RE.search(label or ''))


def _stem_from_label(label):
    """Bare place stem: 'Shibuya-ku' / 'Shibuya City' / '渋谷区' → stem."""
    text = _normalize_label(label)
    if not text:
        return ''
    prev = None
    while prev != text:
        prev = text
        text = _STEM_SUFFIX_RE.sub('', text).strip(' -')
    return text


def _looks_ward_like(tags, label):
    """Heuristic ward/ku/borough — not Tokyo-specific."""
    tags = tags or {}
    place = (tags.get('place') or '').lower()
    if place in ('suburb', 'borough', 'quarter'):
        return True
    name = _normalize_label(label)
    name_ja = _normalize_label(tags.get('name') or '')
    if name.endswith('-ku') or name.lower().endswith(' ward'):
        return True
    if name_ja.endswith('区') or name.endswith('区'):
        return True
    # Japan special wards often admin_level=7 with place=city; 区 in any name tag.
    for key in _name_tag_keys(tags):
        val = _normalize_label(tags.get(key) or '')
        if val.endswith('区') or val.lower().endswith('-ku'):
            return True
    return False


def _looks_city_like(tags, label):
    tags = tags or {}
    place = (tags.get('place') or '').lower()
    if place in ('city', 'town', 'municipality'):
        return True
    name = _normalize_label(label)
    if name.lower().endswith(' city') or name.lower().endswith('-shi'):
        return True
    if name.endswith('市'):
        return True
    for key in _name_tag_keys(tags):
        val = _normalize_label(tags.get(key) or '')
        if val.endswith('市') or val.lower().endswith(' city'):
            return True
    return False


def _variant_labels(tags, primary_labels):
    """Expand admin/place names into flyer spelling variants (general).

    Wards/ku-like → stem, stem-ku, stem City (and JA 区 forms already in tags).
    City/shi-like → stem, stem City.
    Bare colliding stems (Chuo, Kita, …) stay; owner reviews before Accept.
    """
    out = []
    seen = set()
    tags = tags or {}

    def add(label):
        name = _normalize_label(label)
        if not name or _is_chome_noise(name):
            return
        key = _label_key(name)
        if key in seen:
            return
        seen.add(key)
        out.append(name)

    for label in primary_labels:
        add(label)

    # Prefer an English-ish stem when present for -ku / City variants.
    en = _normalize_label(tags.get('name:en') or tags.get('alt_name:en') or '')
    stem_source = en or (primary_labels[0] if primary_labels else '')
    stem = _stem_from_label(stem_source)
    if not stem or _is_chome_noise(stem):
        return out

    # ASCII stem only for -ku / City — avoid '渋谷-ku'.
    ascii_stem = bool(re.fullmatch(r"[A-Za-z][A-Za-z .'-]*", stem))

    ward_like = any(_looks_ward_like(tags, lab) for lab in primary_labels) or (
        _looks_ward_like(tags, stem_source)
    )
    city_like = any(_looks_city_like(tags, lab) for lab in primary_labels) or (
        _looks_city_like(tags, stem_source)
    )

    if ascii_stem and ward_like:
        add(stem)
        add('%s-ku' % stem)
        add('%s City' % stem)
    elif ascii_stem and city_like:
        add(stem)
        add('%s City' % stem)
    elif ascii_stem and tags.get('boundary') == 'administrative':
        # Unknown admin division: still offer bare + City (safe for flyers).
        add(stem)
        add('%s City' % stem)

    return out


def _primary_names_from_tags(tags):
    tags = tags or {}
    names = []
    seen = set()
    for key in _name_tag_keys(tags):
        value = tags.get(key)
        if not value:
            continue
        # Prefer the first segment when semicolon-separated.
        for part in str(value).split(';'):
            label = _normalize_label(part.split(',', 1)[0])
            if not label or _is_chome_noise(label):
                continue
            key_l = _label_key(label)
            if key_l in seen:
                continue
            seen.add(key_l)
            names.append(label)
    return names


def _names_from_overpass(payload, city_key):
    out = []
    seen = set()
    for element in (payload or {}).get('elements') or []:
        tags = element.get('tags') or {}
        primaries = _primary_names_from_tags(tags)
        if not primaries:
            continue
        for label in _variant_labels(tags, primaries):
            _add_suggestion(out, seen, label, city_key)
    return out


def _post_overpass(session, url, body, timeout=45):
    response = session.post(
        url,
        data=body,
        headers={'User-Agent': _USER_AGENT},
        timeout=timeout,
    )
    if response.status_code >= 400:
        logger.warning(
            'Overpass HTTP %s at %s: %s',
            response.status_code,
            url,
            (response.text or '')[:300],
        )
        response.raise_for_status()
    # Some mirrors return 200 HTML error pages — treat as failure.
    content_type = (response.headers.get('Content-Type') or '').lower()
    text_head = (response.text or '')[:40].lstrip().lower()
    if 'json' not in content_type and not text_head.startswith('{'):
        raise requests.RequestException(
            'Overpass non-JSON response from %s' % url
        )
    return response.json()


def suggest_osm_aliases(
    city_name,
    *,
    lat=None,
    lng=None,
    radius_m=None,
    session=None,
    overpass_url=None,
    overpass_urls=None,
):
    """Return OSM admin + place names inside pin + radius (with variants).

    Empty list when lat/lng missing (cannot filter by radius). Tries Overpass
    mirrors on transport/HTTP failure. Raises only if every candidate fails,
    so the view can decide; partial success returns names.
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
    body = {'data': _overpass_ql(lat_f, lng_f, radius_m)}

    if overpass_url:
        urls = [overpass_url]
    elif overpass_urls:
        urls = list(overpass_urls)
    else:
        urls = list(OVERPASS_URLS)

    last_error = None
    try:
        for index, url in enumerate(urls):
            try:
                payload = _post_overpass(session, url, body)
                return _names_from_overpass(payload, city_key)
            except (requests.RequestException, ValueError, TypeError) as exc:
                last_error = exc
                logger.warning(
                    'Overpass suggest failed at %s (%s); trying next mirror',
                    url,
                    exc,
                )
                # Brief pause before next mirror — polite + avoids stampede.
                if index + 1 < len(urls):
                    time.sleep(0.35)
        if last_error is not None:
            raise last_error
        return []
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


# Statute mile. DB still stores coverage_radius_km; API/UI use miles and
# convert here / in city_registry (LAF-149 redo — no RenameField).
_METERS_PER_MILE = 1609.344
_KM_PER_MILE = 1.609344
# ~1–125 mi ≈ historical 1–200 km clamp for Suggest bias.
_MIN_RADIUS_MILES = 1.0
_MAX_RADIUS_MILES = 125.0


def resolve_coverage_radius_m(radius_miles=None, default_m=_DEFAULT_RADIUS_M):
    """Convert optional miles to meters; clamp 1–125 mi. None → default meters.

    Blank / invalid keeps the historical ~40 km (= 40000 m) Places default,
    which is about 24.85 miles. Admin UI labels that as ~25 miles.
    """
    if radius_miles is None or radius_miles == '':
        return float(default_m)
    try:
        miles = float(radius_miles)
    except (TypeError, ValueError):
        return float(default_m)
    if miles <= 0:
        return float(default_m)
    # Keep Suggest bias sane: tiny circles miss wards; huge ones pull neighbors.
    miles = max(_MIN_RADIUS_MILES, min(_MAX_RADIUS_MILES, miles))
    return miles * _METERS_PER_MILE


def radius_miles_from_m(radius_m):
    return round(float(radius_m) / _METERS_PER_MILE, 3)


def km_to_miles(km):
    """DB / legacy coverage_radius_km → miles for API responses (LAF-149)."""
    return float(km) / _KM_PER_MILE


def miles_to_km(miles):
    """API miles → coverage_radius_km storage (LAF-149)."""
    return float(miles) * _KM_PER_MILE


# Back-compat alias for any lingering imports.
def radius_km_from_m(radius_m):
    return round(float(radius_m) / 1000.0, 3)
