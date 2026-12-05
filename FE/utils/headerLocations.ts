// Merge SSR/cached header cities with a live /event/locations/ fetch.
//
// Keep in lockstep with locationSlug.toLocationSlug (accents stripped).
// Inlined so Node's test runner can load this module without a .ts/.js
// import-extension fight that breaks either npm test or `tsc --noEmit`
// (same pattern as cityRegion.ts).

function locationKey(value?: string | null): string {
  return (value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '');
}

/**
 * Live API wins (Account.forLocation — cities with accounts, not events).
 * 2026-12-04: stale SSR props omitted tokyo after it was registered; client
 * only refetched when the list was empty, so new cities never appeared.
 */
export function resolveHeaderLocations(
  initial: string[],
  fetched: string[]
): string[] {
  if (!fetched || fetched.length === 0) {
    return Array.isArray(initial) ? initial.slice() : [];
  }

  const seen = new Set<string>();
  const merged: string[] = [];

  for (const loc of fetched) {
    const key = locationKey(loc);
    if (!key || seen.has(key)) continue;
    seen.add(key);
    merged.push(loc);
  }

  // Keep any SSR-only names that briefly vanished from the API response.
  for (const loc of initial || []) {
    const key = locationKey(loc);
    if (!key || seen.has(key)) continue;
    seen.add(key);
    merged.push(loc);
  }

  return merged;
}
