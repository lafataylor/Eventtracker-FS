"""Fill missing event venue from a venue-like Instagram poster account.

Prefer flyer/caption venue (already in the payload) and AccountDetail
overrides. Only when those are empty AND the posting account looks like a
venue do we use the Instagram handle / display name, optionally confirmed
via Places Text Search. Never invent a pretty name from a personal handle.

Places is injectable and skipped without GOOGLE_MAPS_API_KEY so tests and
local placeholder setups spend nothing (2026-12-04 / LAF-152).
"""

from __future__ import annotations

import logging
import os
import re
from typing import Optional

import requests

logger = logging.getLogger('django')

PLACES_TEXT_SEARCH_URL = 'https://places.googleapis.com/v1/places:searchText'
_PLACES_FIELD_MASK = 'places.displayName,places.types,places.formattedAddress'

# Handle / display tokens that usually mean a physical nightlife or event space.
_VENUE_TOKENS = frozenset({
    'club', 'clubs', 'bar', 'bars', 'venue', 'venues', 'theatre', 'theater',
    'disco', 'lounge', 'nightclub', 'nightclubbing', 'cafe', 'café', 'cafeteria',
    'restaurant', 'resto', 'gallery', 'galeria', 'galería', 'museum', 'museo',
    'brewery', 'brewpub', 'warehouse', 'hall', 'arena', 'stadium', 'ballroom',
    'cellar', 'bistro', 'tavern', 'pub', 'rooftop', 'beachclub', 'spa', 'hotel',
    'salon', 'kitchen', 'church', 'temple', 'basement', 'bunker', 'garden',
    'gardens', 'yard', 'plaza', 'park', 'room', 'rooms', 'space', 'spaces',
    'studio', 'studios', 'atelier', 'cabaret', 'circus', 'amphitheater',
    'amphitheatre', 'opera', 'conservatory', 'bodega', 'cantina', 'speakeasy',
    'discotheque', 'discoteca', 'saloon', 'inn', 'hostel', 'resort',
})

# Google Places types that support treating a Text Search hit as a real venue.
_VENUE_PLACE_TYPES = frozenset({
    'night_club', 'bar', 'restaurant', 'cafe', 'coffee_shop', 'brewery',
    'performing_arts_theater', 'movie_theater', 'art_gallery', 'museum',
    'stadium', 'arena', 'event_venue', 'convention_center', 'banquet_hall',
    'community_center', 'wedding_venue', 'amusement_center', 'bowling_alley',
    'casino', 'spa', 'lodging', 'hotel', 'hostel', 'resort_hotel',
    'tourist_attraction', 'park', 'church', 'place_of_worship',
})

# Personal / promoter / media account cues — do NOT treat as a venue even if
# a weak token like "room" or "studio" appears in a longer personal handle.
_NON_VENUE_TOKENS = frozenset({
    'official', 'music', 'records', 'recordings', 'booking', 'bookings',
    'mgmt', 'management', 'agency', 'promoter', 'collective', 'crew',
    'podcast', 'radio', 'magazine', 'blog', 'news', 'media', 'tv',
    'presents', 'events',  # "events" alone is often a promoter brand
})

_HANDLE_SPLIT_RE = re.compile(
    r'(?:club|bar|venue|theatre|theater|disco|lounge|cafe|café|gallery|'
    r'museum|museo|brewery|warehouse|hall|arena|stadium|ballroom|cellar|'
    r'bistro|tavern|pub|rooftop|spa|hotel|salon|kitchen|church|temple|'
    r'basement|bunker|garden|plaza|park|room|space|studio|cabaret|'
    r'discoteca|speakeasy)',
    re.IGNORECASE,
)


def normalize_instagram_handle(value):
    """Strip @ and URL noise; return lowercase handle or ''."""
    if value is None:
        return ''
    text = str(value).strip()
    if not text:
        return ''
    text = text.split('?')[0].rstrip('/')
    if 'instagram.com/' in text.lower():
        text = text.split('instagram.com/')[-1]
        text = text.split('/')[0]
    if text.startswith('@'):
        text = text[1:]
    # Handles are [A-Za-z0-9._]
    text = re.sub(r'[^A-Za-z0-9._]', '', text)
    return text.lower()


def _token_set(text):
    raw = re.findall(r'[a-z0-9]+', (text or '').lower())
    return set(raw)


def looks_like_venue_account(handle, display_name=None, biography=None,
                             business_category=None):
    """True only when evidence says the posting account is a place.

    Conservative on purpose (2026-12-04 / LAF-152): promoter collectives,
    DJ/personal accounts, and media pages stay False even when a weak token
    like 'studio' appears. Borderline tokens alone are not enough without a
    venue-shaped display name or business category.
    """
    handle_n = normalize_instagram_handle(handle)
    display = (display_name or '').strip()
    bio = (biography or '').strip()
    category = (business_category or '').strip().lower()

    tokens = _token_set(handle_n) | _token_set(display) | _token_set(category)
    if tokens & _NON_VENUE_TOKENS and not (tokens & {
            'club', 'bar', 'venue', 'theatre', 'theater', 'nightclub',
            'disco', 'discoteca', 'lounge', 'ballroom', 'warehouse'}):
        # "fooevents" / "barmusic" style promoter/media without a strong place
        # word → not a venue account.
        if 'bar' not in tokens and 'club' not in tokens:
            return False

    strong = tokens & {
        'club', 'clubs', 'bar', 'bars', 'venue', 'venues', 'theatre', 'theater',
        'disco', 'discoteca', 'lounge', 'nightclub', 'brewery', 'warehouse',
        'ballroom', 'cellar', 'tavern', 'pub', 'rooftop', 'beachclub',
        'speakeasy', 'cabaret', 'arena', 'stadium',
    }
    if strong:
        return True

    # Display / category phrases Google and IG use for places.
    category_hints = (
        'night club', 'nightclub', 'dance club', 'bar', 'lounge', 'venue',
        'performing arts', 'music venue', 'concert hall', 'restaurant',
        'cafe', 'café', 'art gallery', 'museum', 'hotel', 'brewery',
    )
    hay = f'{display} {category} {bio}'.lower()
    if any(h in hay for h in category_hints):
        # Bio "every friday at our club" is not enough alone — need the
        # account itself to claim place identity (display/category), not a
        # caption about someone else's room.
        if category or _token_set(display) & _VENUE_TOKENS:
            return True
        if re.search(r'\b(we are|we\'re|our)\b.{0,40}\b(club|bar|venue|lounge)\b',
                     hay):
            return True

    weak = tokens & {'cafe', 'café', 'restaurant', 'gallery', 'museum',
                     'museo', 'hotel', 'spa', 'hall', 'room', 'space',
                     'studio', 'studios', 'kitchen', 'garden', 'plaza', 'park'}
    if weak and display and _token_set(display) & weak:
        # Weak token only when the public display name also carries it
        # (e.g. handle "x" display "Studio Number One").
        return True

    # Concatenated handles like clubteegee / sound_nightclub.
    if handle_n and _HANDLE_SPLIT_RE.search(handle_n.replace('_', '').replace('.', '')):
        return True
    if handle_n and _HANDLE_SPLIT_RE.search(handle_n):
        return True

    return False


def venue_label_from_account(handle, display_name=None):
    """Pick a non-invented location label: display name, else raw handle."""
    display = (display_name or '').strip()
    if display:
        return display
    handle_n = normalize_instagram_handle(handle)
    return handle_n or None


def _names_compatible(place_name, handle, display_name=None):
    """Places hit must share identity with the account — no random nearby POI."""
    place_tokens = _token_set(place_name)
    account_tokens = _token_set(handle) | _token_set(display_name)
    if not place_tokens or not account_tokens:
        return False
    # Drop ultra-generic words so "Club" alone never matches.
    generic = {'the', 'and', 'de', 'la', 'el', 'los', 'las', 'del', 'club',
               'bar', 'venue', 'lounge', 'cafe', 'café', 'hotel', 'space',
               'room', 'studio'}
    specific_account = account_tokens - generic
    specific_place = place_tokens - generic
    if specific_account and specific_place & specific_account:
        return True
    # Compact compare: clubteegee vs "Club Tee Gee"
    compact_place = re.sub(r'[^a-z0-9]', '', (place_name or '').lower())
    compact_handle = re.sub(r'[^a-z0-9]', '', normalize_instagram_handle(handle))
    compact_display = re.sub(r'[^a-z0-9]', '', (display_name or '').lower())
    if compact_handle and compact_handle in compact_place:
        return True
    if compact_display and (
            compact_display in compact_place or compact_place in compact_display):
        return True
    if compact_place and compact_handle and compact_place in compact_handle:
        return True
    return False


def places_lookup_venue_name(query, *, city=None, api_key=None, session=None):
    """Return a Places displayName when the hit looks like a real venue.

    Returns None on miss / error / missing key. Never invents.
    """
    api_key = api_key if api_key is not None else os.getenv('GOOGLE_MAPS_API_KEY')
    if not api_key or not (query or '').strip():
        return None
    text_query = (query or '').strip()
    if city and city.strip() and city.strip().lower() not in text_query.lower():
        text_query = f'{text_query} {city.strip()}'
    http = session or requests
    try:
        response = http.post(
            PLACES_TEXT_SEARCH_URL,
            headers={
                'Content-Type': 'application/json',
                'X-Goog-Api-Key': api_key,
                'X-Goog-FieldMask': _PLACES_FIELD_MASK,
            },
            json={'textQuery': text_query, 'pageSize': 5},
            timeout=12,
        )
        if response.status_code != 200:
            logger.info(
                'Places venue lookup HTTP %s for %r',
                response.status_code, text_query[:80])
            return None
        places = (response.json() or {}).get('places') or []
    except Exception as exc:  # noqa: BLE001 — fallback must never break ingest
        logger.info('Places venue lookup failed for %r: %s', text_query[:80], exc)
        return None

    for place in places:
        types = set(place.get('types') or [])
        if not (types & _VENUE_PLACE_TYPES):
            continue
        name = ((place.get('displayName') or {}).get('text') or '').strip()
        if name:
            return {
                'name': name,
                'address': (place.get('formattedAddress') or '').strip() or None,
                'types': sorted(types),
            }
    return None


def apply_venue_account_fallback(
        venue_data,
        *,
        poster_handle=None,
        display_name=None,
        biography=None,
        business_category=None,
        city_hint=None,
        places_lookup=True,
        api_key=None,
        session=None,
):
    """Fill empty venue_data from a venue-like poster. Returns (data, source).

    source is None | 'display_name' | 'places' | 'handle'. Existing non-empty
    venue fields are left untouched.
    """
    data = dict(venue_data or {})
    if any(str(data.get(k) or '').strip() for k in (
            'name', 'address', 'city', 'state', 'country')):
        return data, None

    if not looks_like_venue_account(
            poster_handle, display_name=display_name, biography=biography,
            business_category=business_category):
        return data, None

    # Prefer Places confirmation when enabled — gives a real public name
    # instead of a raw handle — then fall back to display name / handle.
    if places_lookup:
        query = (display_name or '').strip() or normalize_instagram_handle(
            poster_handle)
        hit = places_lookup_venue_name(
            query, city=city_hint, api_key=api_key, session=session)
        if hit and _names_compatible(
                hit['name'], poster_handle, display_name=display_name):
            data['name'] = hit['name']
            if hit.get('address') and not data.get('address'):
                data['address'] = hit['address']
            return data, 'places'
        # Second try: raw handle when display name was the first query.
        handle_n = normalize_instagram_handle(poster_handle)
        if handle_n and query.lower() != handle_n:
            hit = places_lookup_venue_name(
                handle_n, city=city_hint, api_key=api_key, session=session)
            if hit and _names_compatible(
                    hit['name'], poster_handle, display_name=display_name):
                data['name'] = hit['name']
                if hit.get('address') and not data.get('address'):
                    data['address'] = hit['address']
                return data, 'places'

    label = venue_label_from_account(poster_handle, display_name=display_name)
    if not label:
        return data, None
    data['name'] = label
    source = 'display_name' if (display_name or '').strip() else 'handle'
    return data, source
