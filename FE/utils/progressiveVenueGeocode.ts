/**
 * Progressive day-map geocode helpers (Shift+M).
 *
 * Pins come from looking up venue.address, not from stored lat/lng.
 * Venues with an empty address are left unresolved. 2026-12-20 / LAF-287.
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

function streetAddress(venue?: ProgressiveVenue | null): string {
  const address = (venue?.address || '').trim();
  if (!address || address === 'N/A' || address === '...') return '';
  return address;
}

/** Stored payload coords are not the pin source. Always look up the street. */
export function seedCoordsFromEvents(
  events: ProgressiveEvent[] | null | undefined
): Record<number, LatLng> {
  void events;
  return {};
}

/**
 * Events that still need a live geocode: a street address, and no pin
 * yet from this map session's address lookup.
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
    if (!streetAddress(event.venue)) continue;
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
