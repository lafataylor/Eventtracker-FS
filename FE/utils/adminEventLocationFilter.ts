/**
 * Admin events Filter "Event Location" — client-side, same fields as
 * public filter_events location (2026-11-30): venue address/name/city
 * and forLocation. Null-safe: missing venue or empty fields just miss.
 *
 * Structural typing only (no Event import) so node --test can load this
 * without resolving interface/*.tsx.
 */
type LocationFilterEvent = {
  forLocation?: string | null;
  venue?: {
    name?: string | null;
    address?: string | null;
    city?: string | null;
  } | null;
};

export function eventMatchesLocationFilter(
  event: LocationFilterEvent,
  raw: string
): boolean {
  const needle = (raw ?? '').trim().toLowerCase();
  if (!needle) return true;

  const venue = event.venue ?? {};
  const haystacks = [
    venue.address,
    venue.name,
    venue.city,
    event.forLocation,
  ];

  return haystacks.some((field) =>
    String(field ?? '')
      .toLowerCase()
      .includes(needle)
  );
}

/**
 * Autocomplete seeds for the location value box. Prefer name and city
 * (what the owner types) over address alone — address is null on ~60% of
 * venue rows, so name/city suggestions make venue search usable.
 */
export function locationFilterSuggestions(
  events: LocationFilterEvent[] | undefined,
  inputValue: string
): string[] {
  if (!events?.length) return [];

  const needle = (inputValue ?? '').trim().toLowerCase();
  const seen = new Set<string>();
  const out: string[] = [];

  const push = (raw: unknown) => {
    if (typeof raw !== 'string') return;
    const text = raw.trim();
    if (!text) return;
    const key = text.toLowerCase();
    if (seen.has(key)) return;
    if (needle && !key.includes(needle)) return;
    seen.add(key);
    out.push(text);
  };

  for (const event of events) {
    const venue = event.venue ?? {};
    push(venue.name);
    push(venue.city);
    push(venue.address);
    push(event.forLocation);
  }

  return out;
}
