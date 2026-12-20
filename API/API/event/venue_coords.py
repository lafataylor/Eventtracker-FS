"""Attach lat/lng to venues without calling Google.

Map pins derive from the venue address at lookup time (LAF-287,
2026-12-20). Stored Venue.latitude / longitude are not the pin source.
GeocodingCache hits are used only when the cache key is that address.
An empty address has no lookup key and must not fall back to name,
metro, or city. Fall back to GeocodingCache so list/grid/masonry can
sort out-of-region events without new paid geocoding. 2026-11-17;
address-only keys 2026-12-20.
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


def venue_street_address(venue):
    """The address field used as the geocode lookup key, or ''."""
    if venue is None:
        return ''
    address = (getattr(venue, 'address', None) or '').strip()
    if not address or address in ('N/A', '...'):
        return ''
    return address


def venue_address_candidates(venue, metro_hint=None):
    """Cache keys that may already hold this venue's pin.

    The lookup key is the venue address field. Name, metro, and city-only
    strings are not candidates: Love Hour has address null, and looking
    those up wrote the LA city pin. metro_hint is ignored. 2026-12-20.
    """
    del metro_hint
    address = venue_street_address(venue)
    if not address:
        return []
    return [address]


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
    """Stored columns are not the map pin source (LAF-287, 2026-12-20)."""
    del venue
    return None


def coords_for_venue(venue, cache_map=None, metro_hint=None):
    """Return (lat, lng) from an address-keyed GeocodingCache hit, or None."""
    del metro_hint
    candidates = venue_address_candidates(venue)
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

    metro_hints is ignored: empty-address venues have no lookup key.
    """
    del metro_hints
    venues = [v for v in venues if v is not None]
    if not venues:
        return {}
    result = {}
    need_cache = []
    per_venue = {}
    for venue in venues:
        candidates = venue_address_candidates(venue)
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
    """Cache a successful street geocode. Lookup key is Venue.address.

    Returns (wrote_venue, wrote_cache). Empty address writes nothing, so a
    city-only lookup cannot become a venue pin. Never persists the LA city
    geocode pin. The `address` argument is ignored as a cache key; the
    venue address field is the key. 2026-12-20.
    """
    del address
    wrote_venue = False
    wrote_cache = False
    if venue is None:
        return wrote_venue, wrote_cache
    street = venue_street_address(venue)
    if not street:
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

    cached = GeocodingCache.objects.filter(address=street).first()
    if cached is None:
        GeocodingCache.objects.create(
            address=street,
            latitude=lat,
            longitude=lng,
            formatted_address=street,
        )
        wrote_cache = True
    elif not is_finished_venue_pin(cached.latitude, cached.longitude):
        # A prior city-pin cache row would keep sending the map downtown.
        cached.latitude = lat
        cached.longitude = lng
        cached.formatted_address = street
        cached.save(update_fields=[
            'latitude', 'longitude', 'formatted_address'])
        wrote_cache = True

    return wrote_venue, wrote_cache
