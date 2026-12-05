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
