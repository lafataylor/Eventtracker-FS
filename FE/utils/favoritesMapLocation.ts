/**
 * Pick a map-frame city for Favorites (no city page context).
 *
 * Prefer the most common Event.forLocation / poster.forLocation so an
 * LA-heavy favorites list stays LA-framed while a Tokyo pin still draws
 * muted/out-of-region. 2026-12-04.
 */

export type FavoritesMapEvent = {
  forLocation?: string | null;
  poster?: { forLocation?: string | null } | null;
  venue?: { city?: string | null } | null;
};

function firstCityToken(raw?: string | null): string | null {
  if (!raw) return null;
  const first = raw
    .split(',')
    .map((p) => p.trim())
    .find((p) => p.length > 0);
  return first || null;
}

export function eventMapLocationHint(
  event: FavoritesMapEvent
): string | null {
  return (
    firstCityToken(event.forLocation) ||
    firstCityToken(event.poster?.forLocation) ||
    firstCityToken(event.venue?.city) ||
    null
  );
}

/** Majority city hint among events; null when nothing useful. */
export function majorityFavoritesMapLocation(
  events: FavoritesMapEvent[] | null | undefined
): string | null {
  if (!events?.length) return null;
  const counts = new Map<string, { label: string; n: number }>();
  for (const event of events) {
    const hint = eventMapLocationHint(event);
    if (!hint) continue;
    const key = hint.toLowerCase();
    const prev = counts.get(key);
    if (prev) prev.n += 1;
    else counts.set(key, { label: hint, n: 1 });
  }
  let best: { label: string; n: number } | null = null;
  // Array.from: tsconfig target is es5; for-of over Map.values() needs
  // downlevelIteration and breaks `next build` (FAILED deploy 2026-12-04).
  for (const row of Array.from(counts.values())) {
    if (!best || row.n > best.n) best = row;
  }
  return best?.label ?? null;
}
