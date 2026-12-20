/**
 * Build geocode query strings from a venue.
 *
 * The map pin derives from venue.address at lookup time (LAF-287,
 * 2026-12-20). Empty address is not looked up by name, city, or metro.
 *
 * Keep this file free of sibling imports so `node --test --experimental-strip-types`
 * can load it (same constraint as mapFit.ts).
 */

export type VenueLike = {
  name?: string | null;
  address?: string | null;
  city?: string | null;
  state?: string | null;
  country?: string | null;
};

/** Venue fields the detail map link cares about (text + optional pin). */
export type VenueMapLinkLike = VenueLike & {
  latitude?: number | null;
  longitude?: number | null;
  lat?: number | null;
  lng?: number | null;
};

/** Same rules as geocodeConstants.isGeocodeableAddress (kept local for tests). */
function isUsableQuery(location: string): boolean {
  const cleaned = location
    .replace(/\|==\|/g, ', ')
    .replace(/,\s*,/g, ',')
    .replace(/^,\s*|,\s*$/g, '')
    .trim();
  return !!cleaned && cleaned !== 'N/A' && cleaned !== '...';
}

/** Street address used as the map lookup key, or ''. */
export function venueStreetAddress(
  venue?: VenueLike | null
): string {
  const address = (venue?.address || '').trim();
  return isUsableQuery(address) ? address : '';
}

/**
 * Lookup candidates. The only key is the venue address field.
 * Name, city, and metro are never geocoded when the street is missing.
 */
export function venueGeocodeQueries(
  venue?: VenueLike | null
): string[] {
  const address = venueStreetAddress(venue);
  return address ? [address] : [];
}

/** First usable query, or null when nothing is geocodeable. */
export function primaryVenueGeocodeQuery(
  venue?: VenueLike | null
): string | null {
  const queries = venueGeocodeQueries(venue);
  return queries[0] ?? null;
}

/**
 * Venue-pin lookups: the street address only. No name+city and no
 * city-only fallback. 2026-12-20.
 */
export function venuePinGeocodeQueries(
  venue?: VenueLike | null
): string[] {
  return venueGeocodeQueries(venue);
}

/**
 * Fill missing venue.city from event/poster forLocation. Map pins no
 * longer use this as a lookup key; kept for callers that still label
 * a venue with a metro hint.
 */
export function venueForGeocode(
  venue?: VenueLike | null,
  locationHints?: Array<string | null | undefined>
): VenueLike | null {
  if (!venue) return null;
  if ((venue.city || '').trim()) return venue;
  const hint = (locationHints || [])
    .map((h) => (h || '').split(',')[0]?.trim())
    .find((h) => h && h !== 'N/A' && h !== '...');
  if (!hint) return venue;
  return { ...venue, city: hint };
}

/**
 * Detail modal: the venue line is a map link only when a street address
 * exists. Empty address (Love Hour) stays plain text and must not open
 * the map. Stored coords and name+city are not a destination. 2026-12-20.
 */
export function venueHasMapLinkDestination(
  venue?: VenueMapLinkLike | null,
  locationHints?: Array<string | null | undefined>
): boolean {
  void locationHints;
  return Boolean(venueStreetAddress(venue));
}

/**
 * Query for MapDialog / Open in Maps. Null when there is no street.
 * Geocode that address when the map opens; do not use stored lat/lng.
 */
export function venueMapLinkQuery(
  venue?: VenueMapLinkLike | null,
  locationHints?: Array<string | null | undefined>
): string | null {
  void locationHints;
  if (!venueHasMapLinkDestination(venue)) return null;
  return venueStreetAddress(venue) || null;
}

/** Honest map footer: warn only when some listed events lack pins. */
export function mapLocationFooterMessage(options: {
  eventCount: number;
  pinCount: number;
  isGeocoding: boolean;
  processed?: number;
  total?: number;
  language?: string;
}): string {
  const { eventCount, pinCount, isGeocoding, processed, total, language } =
    options;
  const es = language === 'es';

  if (isGeocoding && pinCount === 0) {
    return es
      ? `Procesando ${processed ?? 0} de ${total ?? eventCount} eventos...`
      : `Processing ${processed ?? 0} of ${total ?? eventCount} events...`;
  }

  if (pinCount === 0) {
    return es
      ? 'Ningún evento tiene datos de ubicación.'
      : 'No events have location data. Check console for geocoding details.';
  }

  if (pinCount < eventCount) {
    return es
      ? 'Algunos eventos pueden no tener datos de ubicación.'
      : 'Some events may not have location data.';
  }

  return es
    ? `${pinCount} ubicaciones en el mapa.`
    : `${pinCount} locations on the map.`;
}
