/**
 * Build geocode query strings from a venue.
 *
 * Cards show venue.name even when address is null (~60% of venues). The
 * Shift+M map used to geocode only when address was set, so Favorites could
 * list six named venues and place only the two that already had a street
 * line or GeocodingCache hit. 2026-12-04.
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

function joinParts(
  ...vals: Array<string | null | undefined>
): string {
  return vals
    .map((v) => (v || '').trim())
    .filter((v) => v.length > 0)
    .join(', ');
}

/** Same rules as geocodeConstants.isGeocodeableAddress (kept local for tests). */
function isUsableQuery(location: string): boolean {
  const cleaned = location
    .replace(/\|==\|/g, ', ')
    .replace(/,\s*,/g, ',')
    .replace(/^,\s*|,\s*$/g, '')
    .trim();
  return !!cleaned && cleaned !== 'N/A' && cleaned !== '...';
}

/**
 * Ordered candidates, richest first. Mirrors API venue_address_candidates
 * plus name+region forms so name-only venues can be placed.
 */
export function venueGeocodeQueries(
  venue?: VenueLike | null
): string[] {
  if (!venue) return [];

  const name = (venue.name || '').trim();
  const address = (venue.address || '').trim();
  const city = (venue.city || '').trim();
  const state = (venue.state || '').trim();
  const country = (venue.country || '').trim();

  const out: string[] = [];
  const push = (q: string) => {
    if (!isUsableQuery(q)) return;
    if (out.includes(q)) return;
    out.push(q);
  };

  if (address) {
    push(joinParts(address, city, state, country));
    push(address);
  }

  if (name) {
    push(joinParts(name, city, state, country));
    // Name alone only when no region exists — ambiguous, but better than
    // dropping a pin the card already labels with that venue name.
    if (!city && !state && !country && !address) {
      push(name);
    }
  }

  push(joinParts(city, state, country));
  return out;
}

/** First usable query, or null when nothing is geocodeable. */
export function primaryVenueGeocodeQuery(
  venue?: VenueLike | null
): string | null {
  const queries = venueGeocodeQueries(venue);
  return queries[0] ?? null;
}

function coordsFromMapLinkVenue(
  venue?: VenueMapLinkLike | null
): { lat: number; lng: number } | null {
  if (!venue) return null;
  const lat =
    typeof venue.latitude === 'number'
      ? venue.latitude
      : typeof venue.lat === 'number'
        ? venue.lat
        : null;
  const lng =
    typeof venue.longitude === 'number'
      ? venue.longitude
      : typeof venue.lng === 'number'
        ? venue.lng
        : null;
  if (lat == null || lng == null) return null;
  if (Number.isNaN(lat) || Number.isNaN(lng)) return null;
  return { lat, lng };
}

function venueHasPlaceFields(venue?: VenueLike | null): boolean {
  if (!venue) return false;
  return Boolean(
    (venue.address || '').trim() ||
      (venue.city || '').trim() ||
      (venue.state || '').trim() ||
      (venue.country || '').trim()
  );
}

/**
 * Detail modal: only make the venue line a map link when we have a real
 * destination (street/region and/or cached coords). Name alone — Club Harlem
 * with null address/city/coords — used to look clickable, then openMap built
 * an empty Google Maps search from address fields only. Bare-name geocode is
 * also ambiguous (Harlem NY). 2026-12-04.
 */
export function venueHasMapLinkDestination(
  venue?: VenueMapLinkLike | null
): boolean {
  if (!venue) return false;
  if (coordsFromMapLinkVenue(venue)) return true;
  return venueHasPlaceFields(venue);
}

/**
 * Query for MapDialog / Open in Maps. Null when the venue line should not
 * link. Prefer name+region / street when place fields exist; coords-only
 * falls back to lat,lng (never bare name). Does not borrow forLocation —
 * that bias is for Favorites pins, not the public detail destination.
 */
export function venueMapLinkQuery(
  venue?: VenueMapLinkLike | null
): string | null {
  if (!venueHasMapLinkDestination(venue)) return null;
  if (venueHasPlaceFields(venue)) {
    const q = primaryVenueGeocodeQuery(venue);
    if (q) return q;
  }
  const coords = coordsFromMapLinkVenue(venue);
  if (coords) return `${coords.lat},${coords.lng}`;
  return null;
}

/**
 * Fill missing venue.city from event/poster forLocation so a name-only
 * venue like "Blue Note" with forLocation=Tokyo becomes "Blue Note, Tokyo".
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
