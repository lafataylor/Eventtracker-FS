/**
 * Radar-only Google Maps style: charcoal ground, muted roads, subdued
 * labels, commercial/POI noise suppressed. Standard map / Shift+M keep
 * the default light roadmap. Tuned to match the owner dark-orange Radar
 * screenshot (not a redesign).
 *
 * First-paint note (2026-12-06): Advanced Markers need a mapId. Google
 * docs say JSON `styles` are unavailable with a mapId, but DEMO_MAP_ID +
 * RASTER + styles still works in practice. The first tiles often paint
 * the default light roadmap until a later setOptions / tile refresh
 * (owner saw this only after a two-finger drag). applyRadarMapStyles +
 * nudgeRadarMapTiles + the .radar-styles-ready shell hide that flash.
 */

/** Matches .radar-view background and owner dark-orange screenshot ground. */
export const RADAR_MAP_BACKGROUND = '#151515';

/** Warm orange for rings / sweep / pins — prefs + radar.css. */
export const RADAR_ORANGE = '#FF9B45';

export const RADAR_MAP_STYLES: google.maps.MapTypeStyle[] = [
  { elementType: 'geometry', stylers: [{ color: '#1c1c1c' }] },
  { elementType: 'labels.text.fill', stylers: [{ color: '#6e6e6e' }] },
  { elementType: 'labels.text.stroke', stylers: [{ color: '#1c1c1c' }] },
  {
    featureType: 'administrative',
    elementType: 'geometry',
    stylers: [{ visibility: 'off' }],
  },
  {
    featureType: 'administrative.land_parcel',
    stylers: [{ visibility: 'off' }],
  },
  {
    featureType: 'administrative.neighborhood',
    stylers: [{ visibility: 'off' }],
  },
  {
    featureType: 'landscape',
    elementType: 'geometry',
    stylers: [{ color: '#1a1a1a' }],
  },
  {
    featureType: 'landscape.man_made',
    elementType: 'geometry',
    stylers: [{ color: '#222222' }],
  },
  {
    featureType: 'poi',
    stylers: [{ visibility: 'off' }],
  },
  {
    featureType: 'poi.park',
    elementType: 'geometry',
    stylers: [{ visibility: 'on' }, { color: '#1e2420' }],
  },
  {
    featureType: 'poi.park',
    elementType: 'labels',
    stylers: [{ visibility: 'off' }],
  },
  {
    featureType: 'road',
    elementType: 'geometry',
    stylers: [{ color: '#2a2a2a' }],
  },
  {
    featureType: 'road',
    elementType: 'geometry.stroke',
    stylers: [{ color: '#1c1c1c' }],
  },
  {
    featureType: 'road',
    elementType: 'labels.icon',
    stylers: [{ visibility: 'off' }],
  },
  {
    featureType: 'road',
    elementType: 'labels.text.fill',
    stylers: [{ color: '#5a5a5a' }],
  },
  {
    featureType: 'road.arterial',
    elementType: 'geometry',
    stylers: [{ color: '#303030' }],
  },
  {
    featureType: 'road.highway',
    elementType: 'geometry',
    stylers: [{ color: '#3a3a3a' }],
  },
  {
    featureType: 'road.highway',
    elementType: 'geometry.stroke',
    stylers: [{ color: '#1c1c1c' }],
  },
  {
    featureType: 'road.highway',
    elementType: 'labels.icon',
    stylers: [{ visibility: 'off' }],
  },
  {
    featureType: 'road.local',
    elementType: 'geometry',
    stylers: [{ color: '#262626' }],
  },
  {
    featureType: 'transit',
    stylers: [{ visibility: 'off' }],
  },
  {
    featureType: 'water',
    elementType: 'geometry',
    stylers: [{ color: '#0e1218' }],
  },
  {
    featureType: 'water',
    elementType: 'labels.text.fill',
    stylers: [{ color: '#3d4a5c' }],
  },
];

export function applyRadarMapStyles(
  map: { setOptions: (opts: google.maps.MapOptions) => void } | null | undefined
): boolean {
  if (!map || typeof map.setOptions !== 'function') return false;
  map.setOptions({
    styles: RADAR_MAP_STYLES,
    backgroundColor: RADAR_MAP_BACKGROUND,
  });
  return true;
}

/**
 * Zero-distance pan forces a tile layout pass so DEMO_MAP_ID + JSON styles
 * can stick without waiting for a user gesture.
 */
export function nudgeRadarMapTiles(
  map: { panBy?: (x: number, y: number) => void } | null | undefined
): boolean {
  if (!map || typeof map.panBy !== 'function') return false;
  map.panBy(0, 0);
  return true;
}

/** Reveal the Google layer only after styles were applied and the map idled. */
export function shouldRevealRadarMap(
  stylesApplied: boolean,
  mapIdle: boolean
): boolean {
  return stylesApplied && mapIdle;
}
