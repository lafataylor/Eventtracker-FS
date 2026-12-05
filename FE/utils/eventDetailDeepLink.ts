// Deep-link helpers for in-app event details on city pages.
// 2026-12-05 LAF-183: /event/share/:id used to render Home (Mexico City)
// under the overlay and could break out of an iOS home-screen web clip.
// Share landings now redirect to /{city}/?event=:id so the sheet stays on
// the current city page; closing clears the query instead of history.back
// to the PWA start URL.

export type EventQuery = Record<string, string | string[] | undefined>;

export function eventIdFromQuery(query: EventQuery): string | null {
  const raw = query.event;
  if (Array.isArray(raw)) {
    const first = (raw[0] || '').trim();
    return first || null;
  }
  if (typeof raw === 'string') {
    const id = raw.trim();
    return id || null;
  }
  return null;
}

// Drop only the event deep-link key; keep location-name and the rest.
export function queryWithoutEvent(query: EventQuery): EventQuery {
  const next: EventQuery = { ...query };
  delete next.event;
  return next;
}

export function cityEventDeepLinkPath(
  cityPathValue: string,
  eventId: number | string
): string {
  const base = cityPathValue.endsWith('/')
    ? cityPathValue
    : `${cityPathValue}/`;
  return `${base}?event=${encodeURIComponent(String(eventId))}`;
}
