/**
 * Pure helpers for Shift+M map camera fitting.
 *
 * 2026-12-04: MapController used to lock after the first fitBounds on
 * whatever in-region pins existed then. Seeded/geocoded coords arrive over
 * time, so an early WeHo cluster could stick while later LA-in-region pins
 * never triggered a refit. Signature + plan stay extractable so the race
 * can be regression-tested without mounting Google Maps.
 */

export type LatLngLiteral = { lat: number; lng: number };

export const MAP_FIT_PADDING_PX = 50;
export const MAP_SINGLE_PIN_ZOOM = 14;
/** Debounce while geocoding/seeds trickle in so we do not thrash fitBounds. */
export const MAP_FIT_DEBOUNCE_MS = 200;

/** Order-independent fingerprint of a coords set (5-decimal ~1m). */
export function coordsSetSignature(coords: LatLngLiteral[]): string {
  return coords
    .map((c) => `${Number(c.lat).toFixed(5)},${Number(c.lng).toFixed(5)}`)
    .sort()
    .join('|');
}

/**
 * Prefer in-region pins for the camera; fall back to all pins only when
 * nothing in-region is available yet. Out-of-region markers still draw.
 */
export function resolveMapFitCoords(
  preferCoords: LatLngLiteral[] | undefined | null,
  allCoords: LatLngLiteral[]
): LatLngLiteral[] {
  if (preferCoords && preferCoords.length > 0) return preferCoords;
  return allCoords.filter(
    (c): c is LatLngLiteral =>
      !!c &&
      typeof c.lat === 'number' &&
      typeof c.lng === 'number' &&
      !Number.isNaN(c.lat) &&
      !Number.isNaN(c.lng)
  );
}

/** True when the next fit set differs from the last applied signature. */
export function shouldRefitMap(
  lastSignature: string,
  nextCoords: LatLngLiteral[]
): boolean {
  if (nextCoords.length === 0) return false;
  return coordsSetSignature(nextCoords) !== lastSignature;
}

export type MapFitPlan =
  | { mode: 'center'; center: LatLngLiteral; zoom: number }
  | { mode: 'bounds'; coords: LatLngLiteral[]; padding: number };

/** Single pin → center + zoom; multi → fitBounds with padding. */
export function planMapFit(coords: LatLngLiteral[]): MapFitPlan | null {
  if (!coords.length) return null;
  if (coords.length === 1) {
    return {
      mode: 'center',
      center: coords[0],
      zoom: MAP_SINGLE_PIN_ZOOM,
    };
  }
  return {
    mode: 'bounds',
    coords,
    padding: MAP_FIT_PADDING_PX,
  };
}
