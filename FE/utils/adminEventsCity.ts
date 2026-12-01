/**
 * Admin Manage Events city accordion (LAF-121, 2026-11-30).
 * City selector lives here — not in the Filters sheet — so there is one
 * place to pick a metro. Sections: All cities, then the four served cities.
 * Remembers the last expanded section; only that section mounts its list.
 */

export const ADMIN_EVENTS_ALL_CITIES = 'all';

export const ADMIN_EVENTS_CITY_KEY = 'adminEventsExpandedCity';

/** Owner order under All cities. Values match event.forLocation tags. */
export const ADMIN_EVENTS_CITIES = [
  'Los Angeles',
  'Mexico City',
  'Berlin',
  'Bali',
] as const;

export type AdminEventsCity = (typeof ADMIN_EVENTS_CITIES)[number];

export type AdminEventsCitySection = {
  value: string;
  label: string;
};

export const ADMIN_EVENTS_CITY_SECTIONS: AdminEventsCitySection[] = [
  { value: ADMIN_EVENTS_ALL_CITIES, label: 'All cities' },
  ...ADMIN_EVENTS_CITIES.map((city) => ({ value: city, label: city })),
];

type StorageLike = {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
};

type CityEvent = {
  forLocation?: string | null;
  poster?: { forLocation?: string | null } | null;
};

const citySlug = (value: string): string =>
  value.toLowerCase().replace(/[-\s]/g, '');

const knownSlugs = new Set(
  ADMIN_EVENTS_CITIES.map((city) => citySlug(city))
);

export function isAdminEventsCitySection(value: string): boolean {
  if (value === ADMIN_EVENTS_ALL_CITIES) return true;
  return knownSlugs.has(citySlug(value));
}

export function readRememberedAdminEventsCity(
  storage?: StorageLike | null,
  fallback: string = ADMIN_EVENTS_ALL_CITIES
): string {
  if (!storage) return fallback;
  try {
    const raw = storage.getItem(ADMIN_EVENTS_CITY_KEY);
    if (!raw || !raw.trim()) return fallback;
    const city = raw.trim();
    return isAdminEventsCitySection(city) ? city : fallback;
  } catch {
    return fallback;
  }
}

export function writeRememberedAdminEventsCity(
  city: string,
  storage?: StorageLike | null
): void {
  if (!storage) return;
  try {
    const next =
      city && isAdminEventsCitySection(city)
        ? city
        : ADMIN_EVENTS_ALL_CITIES;
    storage.setItem(ADMIN_EVENTS_CITY_KEY, next);
  } catch {
    // localStorage can throw in private mode — ignore.
  }
}

/**
 * Assigned-city tokens from forLocation (comma-separated metros allowed).
 * Falls back to the poster's account city; skips empty / "general".
 */
export function adminEventAssignedCityTokens(event: CityEvent): string[] {
  const raw = (
    event.forLocation ||
    event.poster?.forLocation ||
    ''
  ).trim();
  if (!raw) return [];
  return raw
    .split(',')
    .map((part) => part.trim())
    .filter((part) => part.length > 0 && part.toLowerCase() !== 'general');
}

export function eventMatchesAdminEventsCity(
  event: CityEvent,
  city: string
): boolean {
  if (!city || city === ADMIN_EVENTS_ALL_CITIES) return true;
  const want = citySlug(city);
  return adminEventAssignedCityTokens(event).some(
    (token) => citySlug(token) === want
  );
}

export function filterAdminEventsByCity<T extends CityEvent>(
  events: T[] | undefined,
  city: string
): T[] {
  if (!events?.length) return [];
  if (!city || city === ADMIN_EVENTS_ALL_CITIES) return events.slice();
  return events.filter((event) => eventMatchesAdminEventsCity(event, city));
}

/** Events to mount in the expanded accordion body (lazy list bind). */
export function adminEventsForExpandedCity<T extends CityEvent>(
  events: T[] | undefined,
  expandedCity: string
): T[] {
  // No expanded section → mount nothing (collapsed accordion).
  if (!expandedCity) return [];
  return filterAdminEventsByCity(events, expandedCity);
}
