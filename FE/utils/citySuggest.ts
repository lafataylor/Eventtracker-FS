/**
 * New city… Suggest / Regenerate timing (LAF-151).
 *
 * Default axios timeout is 30s. Places depth + OSM Overpass mirrors need more
 * wall time; a short client timeout showed as "Neighborhood suggestions
 * unavailable" with 0 aliases while the map (fast geocode) still worked.
 */
export const SUGGEST_CITY_PLACES_TIMEOUT_MS = 120000;
