// 2026-12-14: Offerings and Genres filter lists pin the five tags that appear
// on the most events currently loaded for the page, then list the rest A–Z.
// Count from those loaded events (the events prop the city page already
// passes), not a historical city-wide total.

export type FilterTagField = 'offering' | 'genres';

export type RankedFilterTags = {
  top: string[];
  rest: string[];
  showDivider: boolean;
};

const TOP_N = 5;

function tagsFromValue(value: unknown): string[] {
  if (value == null) return [];
  const seen = new Set<string>();
  const tags: string[] = [];
  for (const part of String(value).toLowerCase().split(',')) {
    const tag = part.trim();
    if (!tag || seen.has(tag)) continue;
    seen.add(tag);
    tags.push(tag);
  }
  return tags;
}

type FilterTagEvent = {
  offering?: string | null;
  genres?: string | null;
} | null | undefined;

export function countFilterTags(
  events: FilterTagEvent[],
  field: FilterTagField
): Map<string, number> {
  const counts = new Map<string, number>();
  for (const event of events) {
    if (!event) continue;
    for (const tag of tagsFromValue(event[field])) {
      counts.set(tag, (counts.get(tag) ?? 0) + 1);
    }
  }
  return counts;
}

export function rankFilterTags(counts: Map<string, number>): RankedFilterTags {
  const byFrequency = Array.from(counts.entries()).sort((a, b) => {
    if (b[1] !== a[1]) return b[1] - a[1];
    return a[0].localeCompare(b[0]);
  });
  const top = byFrequency.slice(0, TOP_N).map(([tag]) => tag);
  const topSet = new Set(top);
  const rest = Array.from(counts.keys())
    .filter((tag) => !topSet.has(tag))
    .sort((a, b) => a.localeCompare(b));
  return {
    top,
    rest,
    showDivider: top.length > 0 && rest.length > 0,
  };
}

export function rankedFilterSections(
  events: FilterTagEvent[],
  field: FilterTagField
): RankedFilterTags {
  return rankFilterTags(countFilterTags(events, field));
}

export function filterRankedSections(
  ranked: RankedFilterTags,
  query: string
): RankedFilterTags {
  const needle = query.toLowerCase();
  const top = ranked.top.filter((tag) => tag.includes(needle));
  const rest = ranked.rest.filter((tag) => tag.includes(needle));
  return {
    top,
    rest,
    showDivider: top.length > 0 && rest.length > 0,
  };
}
