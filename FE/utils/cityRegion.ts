// Out-of-region: venue farther than the city page's per-city miles threshold
// from its downtown center. Used to push far events to the bottom of each
// date section and give them a quiet visual cue (list / grid / masonry /
// cards / map). Display/sort only — never deletes listings.
// 2026-11-17: owner chose 20 miles and FE-side sort; no paid geocoding
// for this path — only coords already on the venue (or from GeocodingCache).
// 2026-12-04 Phase 4: threshold comes from ServedCity / public registry
// (default still 20) so Tokyo vs Bali vs LA can differ without a redeploy.

export const OUT_OF_REGION_MILES = 20;

export type LatLng = { lat: number; lng: number };

// Keep in lockstep with locationSlug.toLocationSlug (accents stripped).
// Inlined so Node's test runner can load this module without a .ts/.js
// import-extension fight that breaks either npm test or `tsc --noEmit`.
function centerSlug(value?: string | null): string {
  return (value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '');
}

// Downtown centers for the four city pages. Chosen as well-known civic /
// tourist centers so "20 miles from here" matches how people think of the
// metro, not airport or geographic centroids.
export const CITY_CENTERS: Record<string, LatLng> = {
  // Mexico City — Zócalo / Centro Histórico
  mexicocity: { lat: 19.4326, lng: -99.1332 },
  // Los Angeles — City Hall / Civic Center, Downtown
  losangeles: { lat: 34.0522, lng: -118.2437 },
  // Berlin — Brandenburg Gate / Mitte
  berlin: { lat: 52.5163, lng: 13.3777 },
  // Bali — Denpasar Puputan Square (island capital; Bali has no single
  // downtown, but Denpasar is the civic center the page maps to)
  bali: { lat: -8.6705, lng: 115.2126 },
};

// Admin-added metros from GET /event/served-cities/ (LAF-141).
let _registryCenters: Record<string, LatLng> = {};
// Per-city out-of-region miles from the same registry (Phase 4).
let _registryThresholds: Record<string, number> = {};

export type RegistryCityRow = {
  slug?: string | null;
  name?: string | null;
  lat?: number | null;
  lng?: number | null;
  out_of_region_miles?: number | null;
};

export function mergeRegistryCityCenters(
  rows: Array<RegistryCityRow> | null | undefined,
  options?: { replace?: boolean }
): void {
  const nextCenters: Record<string, LatLng> = options?.replace
    ? {}
    : { ..._registryCenters };
  const nextThresholds: Record<string, number> = options?.replace
    ? {}
    : { ..._registryThresholds };
  for (const row of rows || []) {
    const slug = centerSlug(row.slug || row.name || '');
    if (!slug) continue;
    if (typeof row.lat === 'number' && typeof row.lng === 'number') {
      if (!Number.isNaN(row.lat) && !Number.isNaN(row.lng)) {
        nextCenters[slug] = { lat: row.lat, lng: row.lng };
      }
    }
    if (
      typeof row.out_of_region_miles === 'number' &&
      !Number.isNaN(row.out_of_region_miles) &&
      row.out_of_region_miles > 0
    ) {
      nextThresholds[slug] = row.out_of_region_miles;
    }
  }
  _registryCenters = nextCenters;
  _registryThresholds = nextThresholds;
}

export function registryCityCenters(): Record<string, LatLng> {
  return { ..._registryCenters };
}

export function registryOutOfRegionMiles(): Record<string, number> {
  return { ..._registryThresholds };
}

/** Haversine distance in miles between two WGS84 points. */
export function haversineMiles(a: LatLng, b: LatLng): number {
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const R = 3958.7613; // Earth radius in miles
  const dLat = toRad(b.lat - a.lat);
  const dLng = toRad(b.lng - a.lng);
  const lat1 = toRad(a.lat);
  const lat2 = toRad(b.lat);
  const h =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
}

export function cityCenterForLocation(
  locationName?: string | null
): LatLng | null {
  if (!locationName) return null;
  const slug = centerSlug(locationName);
  return CITY_CENTERS[slug] ?? _registryCenters[slug] ?? null;
}

/**
 * Per-city out-of-region threshold from the registry, else the global
 * default of 20. Display/sort only.
 */
export function outOfRegionMilesForLocation(
  locationName?: string | null
): number {
  if (!locationName) return OUT_OF_REGION_MILES;
  const slug = centerSlug(locationName);
  const fromRegistry = _registryThresholds[slug];
  if (
    typeof fromRegistry === 'number' &&
    !Number.isNaN(fromRegistry) &&
    fromRegistry > 0
  ) {
    return fromRegistry;
  }
  return OUT_OF_REGION_MILES;
}

export function isOutsideRegion(
  coords: LatLng | null | undefined,
  locationName?: string | null,
  thresholdMiles?: number | null
): boolean {
  if (!coords) return false;
  const center = cityCenterForLocation(locationName);
  if (!center) return false;
  if (
    typeof coords.lat !== 'number' ||
    typeof coords.lng !== 'number' ||
    Number.isNaN(coords.lat) ||
    Number.isNaN(coords.lng)
  ) {
    return false;
  }
  const threshold =
    typeof thresholdMiles === 'number' &&
    !Number.isNaN(thresholdMiles) &&
    thresholdMiles > 0
      ? thresholdMiles
      : outOfRegionMilesForLocation(locationName);
  return haversineMiles(center, coords) > threshold;
}

/** Read lat/lng already attached to a venue (API GeocodingCache enrichment). */
export function coordsFromVenue(venue?: {
  latitude?: number | null;
  longitude?: number | null;
  lat?: number | null;
  lng?: number | null;
} | null): LatLng | null {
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

/**
 * Stable partition: in-region first (original relative order), then
 * out-of-region (original relative order). Events with unknown coords stay
 * with the in-region group so we never demote without evidence.
 */
export function sortInRegionFirst<T>(
  items: T[],
  isOutside: (item: T) => boolean
): T[] {
  if (!items.length) return items;
  const inside: T[] = [];
  const outside: T[] = [];
  for (const item of items) {
    if (isOutside(item)) outside.push(item);
    else inside.push(item);
  }
  if (outside.length === 0) return items;
  return inside.concat(outside);
}

export function eventIsOutsideRegion(
  event: { venue?: Parameters<typeof coordsFromVenue>[0] },
  locationName?: string | null,
  coordsOverride?: LatLng | null
): boolean {
  const coords = coordsOverride ?? coordsFromVenue(event.venue);
  return isOutsideRegion(coords, locationName);
}
