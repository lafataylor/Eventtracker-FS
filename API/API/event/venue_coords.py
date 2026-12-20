"""Attach lat/lng to venues without calling Google.

Prefer coords already persisted on the Venue row (on-demand geocode
write-back, LAF-171). Fall back to GeocodingCache hits so list/grid/masonry
can sort out-of-region events without new paid geocoding. 2026-11-17;
updated 2026-12-04 for name+metro cache keys and stored venue pins.
"""
from c_admin.models import GeocodingCache

# Google city-level geocode for "Los Angeles, CA, USA". This is not a venue
# pin: Love Hour (105273) and Post Mix Film Lab (105097) both carried it
# while the real places are in Koreatown and Hollywood. The app registry
# center 34.0522, -118.2437 is a different point. 2026-12-20.
LOS_ANGELES_CITY_GEOCODE_PIN = (34.0549076, -118.242643)


def is_los_angeles_city_geocode_pin(latitude, longitude):
    """True when coords are the LA city geocode, including 6-decimal rounding."""
    try:
        lat = float(latitude)
        lng = float(longitude)
    except (TypeError, ValueError):
        return False
    city_lat, city_lng = LOS_ANGELES_CITY_GEOCODE_PIN
    return (
        round(lat, 6) == round(city_lat, 6)
        and round(lng, 6) == round(city_lng, 6)
    )


def is_finished_venue_pin(latitude, longitude):
    if latitude is None or longitude is None:
        return False
    return not is_los_angeles_city_geocode_pin(latitude, longitude)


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
    # City-level LA pin is unfinished: map/feed should look up the venue.
    if not is_finished_venue_pin(lat, lng):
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
        if hit is not None and is_finished_venue_pin(hit[0], hit[1]):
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
            if hit is not None and is_finished_venue_pin(hit[0], hit[1]):
                result[venue_id] = hit
                break
    return result


def persist_venue_coords(venue, latitude, longitude, address=None):
    """Fill-empty write of lat/lng onto Venue (+ optional GeocodingCache).

    Returns (wrote_venue, wrote_cache). Never overwrites a finished venue
    pin. The LA city geocode pin is unfinished, so a later real lookup may
    replace it. Never persists that city pin as a venue pin. 2026-12-20.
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

    if not is_finished_venue_pin(lat, lng):
        return wrote_venue, wrote_cache

    existing_finished = is_finished_venue_pin(venue.latitude, venue.longitude)
    if not existing_finished:
        venue.latitude = lat
        venue.longitude = lng
        venue.save(update_fields=['latitude', 'longitude'])
        wrote_venue = True

    cleaned = (address or '').strip()
    if cleaned:
        cached = GeocodingCache.objects.filter(address=cleaned).first()
        if cached is None:
            GeocodingCache.objects.create(
                address=cleaned,
                latitude=lat,
                longitude=lng,
                formatted_address=cleaned,
            )
            wrote_cache = True
        elif not is_finished_venue_pin(cached.latitude, cached.longitude):
            # A prior city-pin cache row would keep sending the map downtown.
            cached.latitude = lat
            cached.longitude = lng
            cached.formatted_address = cleaned
            cached.save(update_fields=[
                'latitude', 'longitude', 'formatted_address'])
            wrote_cache = True

    return wrote_venue, wrote_cache
