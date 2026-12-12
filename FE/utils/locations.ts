import { extractLocationsFromEvents } from './utils';
import { fetchServedCities } from './servedCities';
import { locationsFromApiPayload } from './headerLocationsApi';

export { resolveHeaderLocations } from './headerLocations';

// Single source of truth for the API base URL. The trailing slash is
// stripped because utils build `${base}/path` while the axios client appends
// its own '/' — a doubled slash turns into '/v1//...' which the auth
// middleware rejects with 403.
export const getApiBase = () =>
  (process.env.NEXT_PUBLIC_API_BASE_URL ||
    'https://eventtrackerapi.lafaslist.com/v1').replace(/\/+$/, '');

const formatTodayForApi = () => {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');
  const year = now.getFullYear();
  return `${month}/${day}/${year}`;
};

export async function fetchAllLocations(
  apiBase: string = getApiBase()
): Promise<string[]> {
  // Warm map centers for admin-added cities (LAF-141); ignore failures.
  // servedCities does not import this module, so the cycle is one-way.
  void fetchServedCities(apiBase);

  try {
    const res = await fetch(`${apiBase}/event/locations/`);
    if (res.ok) {
      const json = await res.json();
      // Live /event/locations/ is a bare array (measured 2026-12-11).
      // json.data was always empty, so the city switcher chevron only
      // appeared when today's events already spanned several cities.
      const data = locationsFromApiPayload(json);
      if (data.length > 0) return data;
    }
  } catch {
    // fall through to events-based discovery
  }

  try {
    const date = formatTodayForApi();
    const res = await fetch(`${apiBase}/event/date/?date=${date}`);
    if (res.ok) {
      const json = await res.json();
      return extractLocationsFromEvents(json.data ?? []);
    }
  } catch {
    // no locations available
  }

  return [];
}
