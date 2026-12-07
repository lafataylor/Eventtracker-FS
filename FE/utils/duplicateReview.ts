// Keyboard review on /admin/duplicates (owner 2026-11-14):
// the fuller flyer starts selected, Enter keeps it and hops to the next
// group, arrows pick a different card, Space pins an extra listing so
// two of three can stay.

export function initialKeepId(
  eventIds: number[],
  suggestedKeepId?: number | null,
): number | null {
  if (suggestedKeepId != null && eventIds.includes(suggestedKeepId)) {
    return suggestedKeepId;
  }
  return eventIds[0] ?? null;
}

export function moveFocus(
  eventIds: number[],
  current: number | null,
  direction: -1 | 1,
): number | null {
  if (eventIds.length === 0) {
    return null;
  }
  const at = current == null ? -1 : eventIds.indexOf(current);
  const start = at < 0 ? 0 : at;
  const next = (start + direction + eventIds.length) % eventIds.length;
  return eventIds[next];
}

export function arrowPicks(
  eventIds: number[],
  picks: number[],
  focus: number | null,
  direction: -1 | 1,
  pinningExtras: boolean,
): { picks: number[]; focus: number | null } {
  const nextFocus = moveFocus(eventIds, focus, direction);
  if (!pinningExtras && picks.length <= 1) {
    return { picks: nextFocus == null ? [] : [nextFocus], focus: nextFocus };
  }
  return { picks, focus: nextFocus };
}

/** Space pins or unpins the focused card. Never leaves the set empty. */
export function togglePinned(picks: number[], id: number): number[] {
  if (picks.includes(id)) {
    const next = picks.filter((x) => x !== id);
    return next.length > 0 ? next : picks;
  }
  return picks.concat(id);
}

export type ReviewKeyAction =
  | { type: 'keep' }
  | { type: 'keep_all' }
  | { type: 'delete_all' }
  | { type: 'arrow'; direction: -1 | 1 }
  | { type: 'pin' };

// Enter keeps the highlighted flyer. [ and ] sit next to Return, so they
// are Keep all and Delete all. Arrows stay on picking a card — a right
// arrow must not keep-all or you could not choose a different flyer
// (owner 2026-11-14).
export function reviewKeyAction(key: string): ReviewKeyAction | null {
  if (key === 'Enter') return { type: 'keep' };
  if (key === '[') return { type: 'keep_all' };
  if (key === ']') return { type: 'delete_all' };
  if (key === 'ArrowLeft') return { type: 'arrow', direction: -1 };
  if (key === 'ArrowRight') return { type: 'arrow', direction: 1 };
  if (key === ' ' || key === 'Spacebar') return { type: 'pin' };
  return null;
}

export function idsToKeep(picks: number[], focus: number | null): number[] {
  const ids = picks.length > 0 ? picks.slice() : [];
  if (focus != null && !ids.includes(focus) && picks.length <= 1) {
    return [focus];
  }
  if (focus != null && picks.length > 1 && !ids.includes(focus)) {
    ids.push(focus);
  }
  return ids;
}

/**
 * Match ids for every selected review group, in on-screen order.
 *
 * Bulk Delete all / Keep all used to POST one group at a time. A later call
 * could see empty pending (shared event already cascade-deleted) or fail
 * mid-flight, so only the first group disappeared (owner 2026-12-06). The
 * page now sends this flat list in one resolve call.
 */
export function matchIdsForSelectedGroups(
  groups: { key: number; pairs: { match_id: number }[] }[],
  selected: Iterable<number>,
): number[] {
  const keys = selected instanceof Set ? selected : new Set(selected);
  const ids: number[] = [];
  for (const g of groups) {
    if (!keys.has(g.key)) continue;
    for (const p of g.pairs) {
      ids.push(p.match_id);
    }
  }
  return ids;
}

// Mirrors API/API/event/dedupe.py STRONG_GROUP_SCORE (venue-anchor / ~90+).
const STRONG_GROUP_SCORE = 90;

function pairLooksStrong(p: { score: number; match_type: string }): boolean {
  return p.match_type === 'exact_link' || (p.score || 0) >= STRONG_GROUP_SCORE;
}

/** Header chips for one review group (owner 2026-11-29 / 2026-12-02).

Strong clusters (same Instagram post, or fused score ~90+) may say
"N listings, one event" and "up to X%". Weak review pairs stay pairwise
and must not imply every card is the max match — no "one event".
*/
export function groupHeaderLabels(input: {
  eventCount: number;
  pairs: { score: number; match_type: string }[];
  strong?: boolean;
}): { title: string; match: string } {
  const best = input.pairs.reduce((m, p) => Math.max(m, p.score), 0);
  const samePost = input.pairs.some((p) => p.match_type === 'exact_link');
  const strong =
    input.strong === true ||
    (input.strong == null && input.pairs.length > 0 && input.pairs.every(pairLooksStrong));
  if (strong) {
    return {
      title: `${input.eventCount} listings, one event`,
      match: samePost ? 'same Instagram post' : `up to ${Math.round(best)}% match`,
    };
  }
  return {
    title: `${input.eventCount} listings`,
    match: `${Math.round(best)}% match`,
  };
}

/** Six atomic why-matched chips (owner 2026-12-01). Colors for dark UI. */
export type DupeReasonChip = {
  id: string;
  label: string;
  color: string;
};

// Mirrors API/API/event/dedupe.py ATOMIC_CHIPS — used when the API omits chips.
const FALLBACK_ATOMIC: Record<string, DupeReasonChip> = {
  title: { id: 'title', label: 'Title', color: '#38BDF8' },
  place: { id: 'place', label: 'Place', color: '#F59E0B' },
  time: { id: 'time', label: 'Time/day', color: '#A78BFA' },
  flyer: { id: 'flyer', label: 'Flyer', color: '#FB7185' },
  instagram: { id: 'instagram', label: 'Instagram link', color: '#34D399' },
  poster: { id: 'poster', label: 'Same account', color: '#94A3B8' },
};

/** Shared chip shell; color comes from inline style (hex from API).
 * leading-none + justify-center: text-xs default line-height (1rem) made
 * the label sit high in the pill (owner 2026-12-01 / LAF-132).
 */
export function dupeReasonChipClass(): string {
  return (
    'inline-flex items-center justify-center rounded-md border px-2 py-1 ' +
    'text-xs font-medium leading-none bg-transparent'
  );
}

/** Inline border/text color for one atomic chip. */
export function dupeReasonChipStyle(color: string): {
  borderColor: string;
  color: string;
} {
  return { borderColor: color, color };
}

/**
 * Atomic chips that hold for EVERY pair in the group (intersection).
 *
 * Owner 2026-12-02: a transitive weak blob used to union Flyer from one
 * edge with Title/Place/Time from others and light all four. Chips must
 * reflect signals that are true for each pair, not the union across the
 * card. Single-pair groups (the weak-edge default) keep that pair's chips.
 * Falls back to Instagram / Title when the API has not yet shipped chips.
 */
export function groupReasonChips(
  pairs: {
    chips?: { id: string; label: string; color: string }[];
    match_type?: string;
  }[],
): DupeReasonChip[] {
  if (pairs.length === 0) return [];

  const lists = pairs.map((p) => {
    if (p.chips && p.chips.length > 0) return p.chips;
    return p.match_type === 'exact_link'
      ? [FALLBACK_ATOMIC.instagram]
      : [FALLBACK_ATOMIC.title];
  });

  const sharedIds = new Set(lists[0].map((c) => c.id).filter(Boolean));
  for (const list of lists.slice(1)) {
    const ids = new Set(list.map((c) => c.id).filter(Boolean));
    Array.from(sharedIds).forEach((id) => {
      if (!ids.has(id)) sharedIds.delete(id);
    });
  }

  const out: DupeReasonChip[] = [];
  const seen = new Set<string>();
  // Preserve first-seen order from the first pair that carries each id.
  for (const list of lists) {
    for (const chip of list) {
      if (!chip?.id || !sharedIds.has(chip.id) || seen.has(chip.id)) continue;
      seen.add(chip.id);
      out.push({
        id: chip.id,
        label: chip.label || FALLBACK_ATOMIC[chip.id]?.label || chip.id,
        color: chip.color || FALLBACK_ATOMIC[chip.id]?.color || '#94A3B8',
      });
    }
  }
  return out;
}
