/**
 * Build geocode query strings from a venue.
 *
 * The map pin derives from venue.address at lookup time (LAF-287,
 * 2026-12-20). Empty address is not looked up by name, city, or metro.
 * When that address has a street but no city, append the event's list
 * city (forLocation / the city page), not a guessed venue city.
 * Owner 2026-12-20, event 105301.
 *
 * Keep this file free of sibling imports so `node --test --experimental-strip-types`
 * can load it (same constraint as mapFit.ts).
 */

/** Display names for city-page slugs, including Tokyo which is live. */
const LIST_CITY_LABELS: Record<string, string> = {
  losangeles: 'Los Angeles',
  mexicocity: 'Mexico City',
  berlin: 'Berlin',
  bali: 'Bali',
  tokyo: 'Tokyo',
};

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

function citySlug(value: string): string {
  return value
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '');
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/** First usable list-city hint, as a display name when we know the slug. */
export function listCityFromHints(
  locationHints?: Array<string | null | undefined>
): string {
  for (const hint of locationHints || []) {
    const first = (hint || '').split(',')[0]?.trim() || '';
    if (!first || first === 'N/A' || first === '...') continue;
    return LIST_CITY_LABELS[citySlug(first)] || first;
  }
  return '';
}

function addressContainsCity(address: string, city: string): boolean {
  const name = (city || '').trim();
  if (!name) return false;
  const pattern = new RegExp(
    `(^|[^\\p{L}\\p{N}])${escapeRegExp(name)}(?=$|[^\\p{L}\\p{N}])`,
    'iu'
  );
  return pattern.test(address);
}

/**
 * True when the stored address already names a city, so the list city
 * must not be appended. Venue city counts only when it is in the address
 * string. A trailing state/country (Pioneertown, CA, USA) also counts.
 */
function addressAlreadyIncludesCity(
  address: string,
  venue: VenueLike | null | undefined,
  listCity: string
): boolean {
  if (listCity && addressContainsCity(address, listCity)) return true;
  const venueCity = (venue?.city || '').trim();
  if (venueCity && addressContainsCity(address, venueCity)) return true;
  for (const city of Object.values(LIST_CITY_LABELS)) {
    if (addressContainsCity(address, city)) return true;
  }
  return /,\s*(?:[A-Z]{2}|California|Mexico|Germany|Indonesia|Japan|USA|United States)\b/i.test(
    address
  );
}

/**
 * Address lookup string. Empty address stays empty. A street with no
 * city gets the event list city appended. Never a city-only query.
 */
export function venueStreetLookupQuery(
  venue?: VenueLike | null,
  locationHints?: Array<string | null | undefined>
): string {
  const address = venueStreetAddress(venue);
  if (!address) return '';
  const listCity = listCityFromHints(locationHints);
  if (!listCity) return address;
  if (addressAlreadyIncludesCity(address, venue, listCity)) return address;
  return `${address}, ${listCity}`;
}

/**
 * Lookup candidates. The key is the venue address, plus the event list
 * city when that address has no city. Name and city-only strings are
 * never geocoded when the street is missing.
 */
export function venueGeocodeQueries(
  venue?: VenueLike | null,
  locationHints?: Array<string | null | undefined>
): string[] {
  const query = venueStreetLookupQuery(venue, locationHints);
  return query ? [query] : [];
}

/** First usable query, or null when nothing is geocodeable. */
export function primaryVenueGeocodeQuery(
  venue?: VenueLike | null,
  locationHints?: Array<string | null | undefined>
): string | null {
  const queries = venueGeocodeQueries(venue, locationHints);
  return queries[0] ?? null;
}

/**
 * Venue-pin lookups: the street address, plus the event list city when
 * the street has none. No name+city and no city-only fallback. 2026-12-20.
 */
export function venuePinGeocodeQueries(
  venue?: VenueLike | null,
  locationHints?: Array<string | null | undefined>
): string[] {
  return venueGeocodeQueries(venue, locationHints);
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
  if (!venueHasMapLinkDestination(venue)) return null;
  return venueStreetLookupQuery(venue, locationHints) || null;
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
