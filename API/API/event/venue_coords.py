"""Attach lat/lng to venues without calling Google.

Prefer coords already persisted on the Venue row (on-demand geocode
write-back, LAF-171). Fall back to GeocodingCache hits so list/grid/masonry
can sort out-of-region events without new paid geocoding. 2026-11-17;
updated 2026-12-04 for name+metro cache keys and stored venue pins.
"""
from c_admin.models import GeocodingCache


def _first_metro_token(value):
    raw = (value or '').strip()
    if not raw:
        return ''
    return raw.split(',', 1)[0].strip()


def venue_address_candidates(venue, metro_hint=None):
    """Address strings that may already sit in GeocodingCache.

    Matches the formats EventsSection / venueGeocodeQuery send: full street
    line, name+region (cards often show name with address null), name+metro
    when city is empty (forLocation / account metro), then city-only.
    """
    if venue is None:
        return []
    name = (venue.name or '').strip()
    address = (venue.address or '').strip()
    city = (venue.city or '').strip()
    state = (venue.state or '').strip()
    country = (venue.country or '').strip()
    metro = _first_metro_token(metro_hint)
    candidates = []
    if address:
        full = ', '.join(p for p in (address, city, state, country) if p)
        candidates.append(full)
        candidates.append(address)
        if not (city or state or country) and metro:
            candidates.append(f'{address}, {metro}')
    if name:
        if city or state or country:
            candidates.append(
                ', '.join(p for p in (name, city, state, country) if p))
        elif metro:
            # Prefer name+metro before bare name so cache hits from on-demand
            # geocode ("Blue Note, Tokyo") win over an ambiguous bare key.
            if metro.lower() not in name.lower():
                candidates.append(f'{name}, {metro}')
            if not address:
                candidates.append(name)
        elif not address:
            candidates.append(name)
    city_line = ', '.join(p for p in (city, state, country) if p)
    if city_line:
        candidates.append(city_line)
    # Dedupe while keeping order
    seen = set()
    unique = []
    for c in candidates:
        if c and c not in seen:
            seen.add(c)
            unique.append(c)
    return unique


def lookup_cached_coords(addresses):
    """Map address -> (lat, lng) for any cache hits. One query."""
    cleaned = [a for a in addresses if a]
    if not cleaned:
        return {}
    rows = GeocodingCache.objects.filter(address__in=cleaned).only(
        'address', 'latitude', 'longitude'
    )
    return {row.address: (row.latitude, row.longitude) for row in rows}


def stored_venue_coords(venue):
    """Return (lat, lng) from Venue columns, or None."""
    if venue is None:
        return None
    lat = getattr(venue, 'latitude', None)
    lng = getattr(venue, 'longitude', None)
    if lat is None or lng is None:
        return None
    return (lat, lng)


def coords_for_venue(venue, cache_map=None, metro_hint=None):
    """Return (lat, lng) from Venue columns or GeocodingCache, or None."""
    stored = stored_venue_coords(venue)
    if stored is not None:
        return stored
    candidates = venue_address_candidates(venue, metro_hint=metro_hint)
    if not candidates:
        return None
    if cache_map is None:
        cache_map = lookup_cached_coords(candidates)
    for candidate in candidates:
        hit = cache_map.get(candidate)
        if hit is not None:
            return hit
    return None


def build_venue_coords_map(venues, metro_hints=None):
    """Bulk-resolve coords for Venue instances. One cache query.

    metro_hints: optional {venue_id: forLocation/metro string} so name-only
    venues match GeocodingCache keys written as "Name, Metro".
    """
    venues = [v for v in venues if v is not None]
    if not venues:
        return {}
    metro_hints = metro_hints or {}
    result = {}
    need_cache = []
    per_venue = {}
    for venue in venues:
        stored = stored_venue_coords(venue)
        if stored is not None:
            result[venue.id] = stored
            continue
        candidates = venue_address_candidates(
            venue, metro_hint=metro_hints.get(venue.id))
        per_venue[venue.id] = candidates
        need_cache.extend(candidates)
    if not need_cache:
        return result
    cache_map = lookup_cached_coords(need_cache)
    for venue_id, candidates in per_venue.items():
        for candidate in candidates:
            hit = cache_map.get(candidate)
            if hit is not None:
                result[venue_id] = hit
                break
    return result


def persist_venue_coords(venue, latitude, longitude, address=None):
    """Fill-empty write of lat/lng onto Venue (+ optional GeocodingCache).

    Returns (wrote_venue, wrote_cache). Never overwrites existing venue pins.
    """
    wrote_venue = False
    wrote_cache = False
    if venue is None:
        return wrote_venue, wrote_cache
    try:
        lat = float(latitude)
        lng = float(longitude)
    except (TypeError, ValueError):
        return wrote_venue, wrote_cache

    if venue.latitude is None or venue.longitude is None:
        venue.latitude = lat
        venue.longitude = lng
        venue.save(update_fields=['latitude', 'longitude'])
        wrote_venue = True

    cleaned = (address or '').strip()
    if cleaned:
        _, created = GeocodingCache.objects.get_or_create(
            address=cleaned,
            defaults={
                'latitude': lat,
                'longitude': lng,
                'formatted_address': cleaned,
            },
        )
        wrote_cache = created

    return wrote_venue, wrote_cache
