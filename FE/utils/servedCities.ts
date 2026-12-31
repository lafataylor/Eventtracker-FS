// Load served metros + map centers from the public registry endpoint.
// Builtins stay in cityRegion / manageAccountsUi; this merges admin-added
// cities so out-of-region sorting and dropdowns learn new names without a
// deploy (LAF-141, 2026-12-04).

import { mergeRegistryCityCenters } from './cityRegion';

export type ServedCityPublic = {
  name: string;
  slug: string;
  lat?: number | null;
  lng?: number | null;
  /** Display/sort miles from downtown; missing → FE falls back to 20. */
  out_of_region_miles?: number | null;
  /** IANA zone for this city's today / 5 AM. Empty when the city has no pin. */
  timezone?: string | null;
};

const apiBaseUrl = () =>
  (process.env.NEXT_PUBLIC_API_BASE_URL ||
    'https://eventtrackerapi.lafaslist.com/v1').replace(/\/+$/, '');

let _cache: ServedCityPublic[] | null = null;
let _inflight: Promise<ServedCityPublic[]> | null = null;

export function cachedServedCities(): ServedCityPublic[] {
  return _cache ? _cache.slice() : [];
}

export async function fetchServedCities(
  apiBase: string = apiBaseUrl()
): Promise<ServedCityPublic[]> {
  if (_cache) return _cache.slice();
  if (_inflight) return _inflight;

  _inflight = (async () => {
    try {
      const res = await fetch(`${apiBase}/event/served-cities/`);
      if (!res.ok) return [];
      const json = await res.json();
      const rows = Array.isArray(json) ? json : json?.data ?? [];
      const cleaned: ServedCityPublic[] = [];
      for (const row of rows) {
        const name = String(row?.name || '').trim();
        if (!name) continue;
        cleaned.push({
          name,
          slug: String(row?.slug || '').trim(),
          lat: typeof row?.lat === 'number' ? row.lat : null,
          lng: typeof row?.lng === 'number' ? row.lng : null,
          out_of_region_miles:
            typeof row?.out_of_region_miles === 'number'
              ? row.out_of_region_miles
              : null,
          timezone:
            typeof row?.timezone === 'string' && row.timezone.trim()
              ? row.timezone.trim()
              : null,
        });
      }
      _cache = cleaned;
      mergeRegistryCityCenters(cleaned, { replace: true });
      return cleaned.slice();
    } catch {
      return [];
    } finally {
      _inflight = null;
    }
  })();

  return _inflight;
}

/** City page clock: stored IANA zone, else Pacific until a pin is saved. */
export function timezoneForServedCity(
  locationName: string,
  rows: ServedCityPublic[] = cachedServedCities()
): string | null {
  const want = String(locationName || '')
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '');
  if (!want) return null;
  for (const row of rows) {
    const slug = String(row.slug || '')
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '');
    const name = String(row.name || '')
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '');
    if (slug === want || name === want) {
      const zone = (row.timezone || '').trim();
      return zone || null;
    }
  }
  return null;
}

/** Test helper — clear module cache between cases. */
export function resetServedCitiesCache(): void {
  _cache = null;
  _inflight = null;
  mergeRegistryCityCenters([], { replace: true });
}
