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
