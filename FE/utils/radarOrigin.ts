/**
 * Radar sweep origin: prefer the viewer's geolocation when the browser
 * provides it; otherwise the served city's saved downtown center pin.
 */

export type LatLng = { lat: number; lng: number };

function isFiniteLatLng(value: LatLng | null | undefined): value is LatLng {
  return (
    !!value &&
    Number.isFinite(value.lat) &&
    Number.isFinite(value.lng) &&
    Math.abs(value.lat) <= 90 &&
    Math.abs(value.lng) <= 180
  );
}

/** User GPS first; city center fallback; null only when neither is usable. */
export function resolveRadarOrigin(
  userLocation: LatLng | null | undefined,
  cityCenter: LatLng | null | undefined
): LatLng | null {
  if (isFiniteLatLng(userLocation)) return { lat: userLocation.lat, lng: userLocation.lng };
  if (isFiniteLatLng(cityCenter)) return { lat: cityCenter.lat, lng: cityCenter.lng };
  return null;
}
