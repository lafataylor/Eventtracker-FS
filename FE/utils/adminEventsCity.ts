/**
 * Admin Manage Events city dropdown (LAF-124, 2026-12-01).
 * Replaces the LAF-121 accordion: one sticky city picker (All + four metros),
 * remembered across sessions. Event lists load from the API in pages of 25
 * for the selected city — matching / filter / sort stay server-side.
 */

export const ADMIN_EVENTS_ALL_CITIES = 'all';

/** localStorage key — keep the LAF-121 key so remembered cities survive. */
export const ADMIN_EVENTS_CITY_KEY = 'adminEventsExpandedCity';

export const ADMIN_EVENTS_PAGE_SIZE = 25;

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

export type AdminEventsCityOption = AdminEventsCitySection & {
  count: number;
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

export function isAdminEventsCitySection(
  value: string,
  extraCities: readonly string[] = []
): boolean {
  if (value === ADMIN_EVENTS_ALL_CITIES) return true;
  if (knownSlugs.has(citySlug(value))) return true;
  const want = citySlug(value);
  return extraCities.some((city) => citySlug(city) === want);
}

export function readRememberedAdminEventsCity(
  storage?: StorageLike | null,
  fallback: string = ADMIN_EVENTS_ALL_CITIES,
  extraCities: readonly string[] = []
): string {
  if (!storage) return fallback;
  try {
    const raw = storage.getItem(ADMIN_EVENTS_CITY_KEY);
    if (!raw || !raw.trim()) return fallback;
    const city = raw.trim();
    // Remember any concrete city string — registry may grow after save.
    if (city === ADMIN_EVENTS_ALL_CITIES) return city;
    if (isAdminEventsCitySection(city, extraCities)) return city;
    if (city.trim()) return city;
    return fallback;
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
    const next = city && city.trim() ? city.trim() : ADMIN_EVENTS_ALL_CITIES;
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

/** @deprecated Accordion lazy bind — kept for tests / transitional callers. */
export function adminEventsForExpandedCity<T extends CityEvent>(
  events: T[] | undefined,
  expandedCity: string
): T[] {
  if (!expandedCity) return [];
  return filterAdminEventsByCity(events, expandedCity);
}

/**
 * Merge API city summary into dropdown options. Prefer the API row order
 * (All + registry metros, including admin-added cities). Fall back to the
 * builtin All + four when the summary is missing.
 */
export function buildAdminEventsCityOptions(
  cities?: Array<{ city?: string; label?: string; count?: number }> | null
): AdminEventsCityOption[] {
  if (cities && cities.length > 0) {
    return cities
      .map((row) => {
        const value = (row.city || '').trim();
        if (!value) return null;
        return {
          value,
          label: (row.label || value).trim() || value,
          count: Number(row.count) || 0,
        };
      })
      .filter((row): row is AdminEventsCityOption => row != null);
  }
  return ADMIN_EVENTS_CITY_SECTIONS.map((section) => ({
    ...section,
    count: 0,
  }));
}

/** Case-insensitive filter of city options by typed query (dropdown search). */
export function filterAdminEventsCityOptions(
  options: AdminEventsCityOption[],
  query: string
): AdminEventsCityOption[] {
  const q = query.trim().toLowerCase();
  if (!q) return options;
  return options.filter(
    (opt) =>
      opt.label.toLowerCase().includes(q) ||
      opt.value.toLowerCase().includes(q)
  );
}

export type AdminEventsListQuery = {
  city: string;
  offset?: number;
  limit?: number;
  sort?: string;
  q?: string;
  account?: string;
  run?: string;
  date?: string;
  date_from?: string;
  date_to?: string;
};

/** Query params for paginated admin/event/ (omit empty). */
export function buildAdminEventsListParams(
  query: AdminEventsListQuery
): Record<string, string | number> {
  const params: Record<string, string | number> = {
    city: query.city || ADMIN_EVENTS_ALL_CITIES,
    limit: query.limit ?? ADMIN_EVENTS_PAGE_SIZE,
    offset: query.offset ?? 0,
  };
  if (query.sort) params.sort = query.sort;
  if (query.q && query.q.trim()) params.q = query.q.trim();
  if (query.account && query.account.trim()) {
    params.account = query.account.trim();
  }
  if (query.run) params.run = query.run;
  if (query.date) params.date = query.date;
  if (query.date_from) params.date_from = query.date_from;
  if (query.date_to) params.date_to = query.date_to;
  return params;
}

type AdminFilterRule = {
  type?: string;
  condition?: string;
  values?: any[];
};

/**
 * Map admin Filter sheet rules onto admin/event/ query params.
 * Date values may be MM/DD/YYYY (Filter.formatDate) — the API accepts both.
 */
export function adminFilterRulesToQuery(
  rules: AdminFilterRule[] | undefined | null
): Pick<AdminEventsListQuery, 'account' | 'run' | 'date' | 'date_from' | 'date_to'> {
  const out: Pick<
    AdminEventsListQuery,
    'account' | 'run' | 'date' | 'date_from' | 'date_to'
  > = {};
  if (!rules?.length) return out;
  for (const rule of rules) {
    const type = rule.type || '';
    if (type === 'account') {
      const raw = rule.values?.[0];
      const account = typeof raw === 'string' ? raw : raw?.value ?? raw?.label;
      if (account) out.account = String(account);
    } else if (type === 'run') {
      const raw = rule.values?.[0];
      const run =
        typeof raw === 'string' ? raw : raw?.value ?? raw?.label ?? '';
      if (run) out.run = String(run);
    } else if (type === 'date') {
      const dateValues = rule.values ?? [];
      if (rule.condition === 'between' && dateValues.length >= 2) {
        out.date_from = String(dateValues[0]);
        out.date_to = String(dateValues[1]);
      } else if (dateValues[0] != null) {
        out.date = String(dateValues[0]);
      }
    }
  }
  return out;
}
