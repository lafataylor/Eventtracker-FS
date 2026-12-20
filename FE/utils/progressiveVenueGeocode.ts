/**
 * Progressive day-map geocode helpers (Shift+M).
 *
 * Show pins that already have coords immediately; only queue venues that
 * still need a name+city (or street) lookup. Pins pop in as each background
 * call returns — do not block first paint. 2026-12-04 / LAF-171.
 *
 * Keep free of sibling imports so node --test can load it.
 */

export type ProgressiveVenue = {
  id?: number | null;
  name?: string | null;
  address?: string | null;
  city?: string | null;
  state?: string | null;
  country?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  lat?: number | null;
  lng?: number | null;
};

export type ProgressiveEvent = {
  id: number;
  venue?: ProgressiveVenue | null;
  forLocation?: string | null;
  poster?: { forLocation?: string | null } | null;
};

export type LatLng = { lat: number; lng: number };

function readCoords(venue?: ProgressiveVenue | null): LatLng | null {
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
  // Inlined: this file stays free of sibling imports for node --test.
  // LA city geocode is not a finished venue pin (2026-12-20).
  if (Math.round(lat * 1e6) === 34054908 && Math.round(lng * 1e6) === -118242643) {
    return null;
  }
  if (lat === 36.7783 && lng === -119.4179) return null;
  return { lat, lng };
}

/** Sync seed: event id → coords already on the venue payload. */
export function seedCoordsFromEvents(
  events: ProgressiveEvent[] | null | undefined
): Record<number, LatLng> {
  const out: Record<number, LatLng> = {};
  for (const event of events || []) {
    const coords = readCoords(event.venue);
    if (coords) out[event.id] = coords;
  }
  return out;
}

/**
 * Events that still need a live geocode: no pin yet in the seed/state map,
 * and a venue with a name or street we can look up.
 */
export function eventsNeedingGeocode(
  events: ProgressiveEvent[] | null | undefined,
  existing: Record<number, LatLng | null | undefined>
): ProgressiveEvent[] {
  const need: ProgressiveEvent[] = [];
  for (const event of events || []) {
    const have = existing[event.id];
    if (
      have &&
      typeof have.lat === 'number' &&
      typeof have.lng === 'number' &&
      !(
        Math.round(have.lat * 1e6) === 34054908 &&
        Math.round(have.lng * 1e6) === -118242643
      ) &&
      !(have.lat === 36.7783 && have.lng === -119.4179)
    ) {
      continue;
    }
    const venue = event.venue;
    if (!venue) continue;
    const name = (venue.name || '').trim();
    const address = (venue.address || '').trim();
    if (!name && !address) continue;
    need.push(event);
  }
  return need;
}

/** Whether the map UI should show a full blocking overlay (never for progressive fill). */
export function shouldBlockMapForGeocode(
  seedCount: number,
  isGeocoding: boolean
): boolean {
  // Progressive fill: always paint the map. Corner spinner is enough.
  void seedCount;
  void isGeocoding;
  return false;
}
