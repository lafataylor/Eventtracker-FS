/**
 * Public Filter "Event Location" free-text suggestions (venue name/city/
 * address + forLocation). Admin Manage Events uses the city accordion
 * instead (adminEventsCity.ts) — no Event Location row in admin Filters.
 *
 * Structural typing only so node --test can load this without Event imports.
 */

type LocationFilterEvent = {
  forLocation?: string | null;
  venue?: {
    name?: string | null;
    address?: string | null;
    city?: string | null;
  } | null;
};

/**
 * Autocomplete seeds for the public Filter location value box.
 * Prefer name and city over address alone — address is null on ~60% of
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
