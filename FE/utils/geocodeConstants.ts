/** California geographic center — was used as a silent "success" fallback and
 *  pinned every failed preview near Fresno. Never treat this as a real result.
 *  2026-11-29: production /admin/geocode/ returns 403 (referrer-restricted
 *  key), so the old fallback always won and Open-in-Maps (address query)
 *  looked correct while the pin did not.
 */
export const PLACEHOLDER_CALIFORNIA_CENTER = {
  lat: 36.7783,
  lng: -119.4179,
} as const;

export function isPlaceholderCaliforniaCenter(coords: {
  lat: number;
  lng: number;
} | null | undefined): boolean {
  if (!coords) return false;
  return (
    coords.lat === PLACEHOLDER_CALIFORNIA_CENTER.lat &&
    coords.lng === PLACEHOLDER_CALIFORNIA_CENTER.lng
  );
}

/** Google city-level geocode for "Los Angeles, CA, USA". Not a venue pin.
 *  Love Hour and Post Mix Film Lab both carried this downtown point
 *  (2026-12-20). Distinct from the registry center 34.0522, -118.2437.
 *  Match 6-decimal rounding so 34.054908 still counts.
 */
export const LOS_ANGELES_CITY_GEOCODE_PIN = {
  lat: 34.0549076,
  lng: -118.242643,
} as const;

function sameRoundedCoord(a: number, b: number): boolean {
  return Math.round(a * 1e6) === Math.round(b * 1e6);
}

export function isLosAngelesCityGeocodePin(
  coords:
    | {
        lat: number;
        lng: number;
      }
    | null
    | undefined
): boolean {
  if (!coords) return false;
  if (typeof coords.lat !== 'number' || typeof coords.lng !== 'number') {
    return false;
  }
  if (Number.isNaN(coords.lat) || Number.isNaN(coords.lng)) return false;
  return (
    sameRoundedCoord(coords.lat, LOS_ANGELES_CITY_GEOCODE_PIN.lat) &&
    sameRoundedCoord(coords.lng, LOS_ANGELES_CITY_GEOCODE_PIN.lng)
  );
}

/** A pin the map may treat as the venue. City-level LA and Fresno are not. */
export function isFinishedVenuePin(
  coords:
    | {
        lat: number;
        lng: number;
      }
    | null
    | undefined
): boolean {
  if (!coords) return false;
  if (typeof coords.lat !== 'number' || typeof coords.lng !== 'number') {
    return false;
  }
  if (Number.isNaN(coords.lat) || Number.isNaN(coords.lng)) return false;
  if (isPlaceholderCaliforniaCenter(coords)) return false;
  if (isLosAngelesCityGeocodePin(coords)) return false;
  return true;
}

/** Pull lat/lng from either a bare Success payload or a `{ data: ... }` wrap. */
export function coordsFromGeocodePayload(
  data: any
): { lat: number; lng: number } | null {
  const payload = data?.latitude != null ? data : data?.data;
  const latitude = payload?.latitude;
  const longitude = payload?.longitude;
  if (
    typeof latitude === 'number' &&
    typeof longitude === 'number' &&
    latitude >= -90 &&
    latitude <= 90 &&
    longitude >= -180 &&
    longitude <= 180
  ) {
    return { lat: latitude, lng: longitude };
  }
  return null;
}

export function isGeocodeableAddress(location: string): boolean {
  const cleaned = location
    .replace(/\|==\|/g, ', ')
    .replace(/,\s*,/g, ',')
    .replace(/^,\s*|,\s*$/g, '')
    .trim();
  return !!cleaned && cleaned !== 'N/A' && cleaned !== '...';
}
