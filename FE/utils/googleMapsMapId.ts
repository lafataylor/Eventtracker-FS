/**
 * Cloud Map ID for Advanced Markers.
 *
 * 2026-11-17: both map mounts used mapId="roadmap". That string is a
 * MapTypeId, not a Cloud Map ID. AdvancedMarker then attaches to a map
 * whose internal element never finished set-up, and Maps throws
 * TypeError on getRootNode (Safari: "undefined is not an object
 * (evaluating 'a.getRootNode')"; stack in maps-api-v3 marker.js / main.js).
 *
 * Google's documented stand-in is DEMO_MAP_ID. Production can override with
 * NEXT_PUBLIC_GOOGLE_MAPS_MAP_ID once a real Map ID exists in Cloud Console.
 */
export const DEMO_GOOGLE_MAPS_MAP_ID = 'DEMO_MAP_ID';

export function resolveGoogleMapsMapId(
  envValue: string | undefined = process.env.NEXT_PUBLIC_GOOGLE_MAPS_MAP_ID
): string {
  const trimmed = (envValue ?? '').trim();
  if (!trimmed || trimmed === 'roadmap') {
    return DEMO_GOOGLE_MAPS_MAP_ID;
  }
  return trimmed;
}

/**
 * Radar must omit mapId so client JSON `styles` apply on first paint.
 * Google docs: Map `styles` are unavailable when a mapId is present; cloud
 * styling needs a real Console Map ID (DEMO_MAP_ID cannot carry styles).
 * #172's setOptions/panBy/hide-until-idle still left cold opens light
 * (2026-12-06). Non-Radar maps keep mapId for Advanced Markers.
 */
export function mapIdForEventsMap(isRadar: boolean): string | undefined {
  if (isRadar) return undefined;
  return resolveGoogleMapsMapId();
}
