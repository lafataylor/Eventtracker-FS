/**
 * Radar sweep origin: prefer the viewer's geolocation when it is relevant
 * to the city page being viewed; otherwise the served city's downtown pin.
 * Viewing /mexicocity must not jump to LA just because the browser reports
 * GPS there (2026-12-04).
 *
 * Haversine is inlined (same Earth radius as cityRegion) so Node's
 * --experimental-strip-types test runner and `tsc --noEmit` both load this
 * module without a .ts/.js import-extension fight.
 */

export type LatLng = { lat: number; lng: number };

/** Same default metro radius as cityRegion.OUT_OF_REGION_MILES. */
export const RADAR_GEO_RELEVANT_MILES = 20;

function isFiniteLatLng(value: LatLng | null | undefined): value is LatLng {
  return (
    !!value &&
    Number.isFinite(value.lat) &&
    Number.isFinite(value.lng) &&
    Math.abs(value.lat) <= 90 &&
    Math.abs(value.lng) <= 180
  );
}

function milesBetween(a: LatLng, b: LatLng): number {
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const R = 3958.7613;
  const dLat = toRad(b.lat - a.lat);
  const dLng = toRad(b.lng - a.lng);
  const lat1 = toRad(a.lat);
  const lat2 = toRad(b.lat);
  const h =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
}

/** Mexico City Zócalo — last-resort seed when the page has no registry pin. */
export const RADAR_FALLBACK_CENTER: LatLng = { lat: 19.4326, lng: -99.1332 };

/**
 * Map `defaultCenter` for Radar: always the served city downtown on first
 * paint. Never geo — cached GPS in another metro was flashing LA on
 * /mexicocity before the city pin stuck (2026-12-04). In-metro geo pans
 * after mount via RadarOriginRecenter only.
 */
export function radarMapSeedCenter(
  cityCenter: LatLng | null | undefined
): LatLng {
  if (isFiniteLatLng(cityCenter)) {
    return { lat: cityCenter.lat, lng: cityCenter.lng };
  }
  return { ...RADAR_FALLBACK_CENTER };
}

/**
 * User GPS when it falls inside maxMiles of the city center; city center
 * otherwise. Null only when neither is usable.
 *
 * @param maxMiles metro radius for "relevant" geo (default 20). Callers
 *   with a ServedCity threshold should pass outOfRegionMilesForLocation.
 */
export function resolveRadarOrigin(
  userLocation: LatLng | null | undefined,
  cityCenter: LatLng | null | undefined,
  maxMiles: number = RADAR_GEO_RELEVANT_MILES
): LatLng | null {
  const threshold =
    typeof maxMiles === 'number' &&
    !Number.isNaN(maxMiles) &&
    maxMiles > 0
      ? maxMiles
      : RADAR_GEO_RELEVANT_MILES;

  if (isFiniteLatLng(userLocation)) {
    // No usable city center → keep geo-first. With a center, ignore GPS
    // that sits outside this city page's metro (CDMX page + LA GPS).
    if (
      !isFiniteLatLng(cityCenter) ||
      milesBetween(userLocation, cityCenter) <= threshold
    ) {
      return { lat: userLocation.lat, lng: userLocation.lng };
    }
  }
  if (isFiniteLatLng(cityCenter)) return { lat: cityCenter.lat, lng: cityCenter.lng };
  return null;
}
