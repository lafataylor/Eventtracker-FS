// List-view chip labels for EventCard. Desktop compact matches mobile:
// genres → offerings → age, one combined list (owner 2026-12-11).
// Mobile already prepended genres (LAF-84, 2026-11-29).
// Delimiter matches Constants.delimiter ('|==|'); inlined so node:test
// can load this module without resolving the Constants class file.

const FIELD_DELIMITER = '|==|';

// LAF-108: same rule as utils/offeringTags.ts (inlined — node:test cannot
// resolve extensionless sibling imports; tsc rejects a .ts extension).
const TICKET_OFFERING_TAGS = new Set(['ticket', 'tickets']);
function filterOfferingTags(tags: string[]): string[] {
  return tags.filter(
    (tag) => !TICKET_OFFERING_TAGS.has(tag.trim().toLowerCase())
  );
}

export type BuildListChipsInput = {
  offering?: string | null;
  genres?: string | null;
  age_barrier?: string | null;
  is_age_restricted?: boolean;
};

function splitChipField(value: string | null | undefined): string[] {
  const raw = value || '';
  return raw
    .split(FIELD_DELIMITER)
    .flatMap((part) => part.split(','))
    .map((s) => s.trim())
    .filter(Boolean);
}

function firstToken(value: string | null | undefined): string {
  if (!value || value.trim() === '') return '';
  return value.split(FIELD_DELIMITER)[0].trim();
}

function hasChip(chips: string[], label: string) {
  const lower = label.toLowerCase();
  return chips.some((c) => c.toLowerCase() === lower);
}

function appendAge(
  chips: string[],
  { age_barrier, is_age_restricted }: BuildListChipsInput
): string[] {
  const out = [...chips];
  const age = firstToken(age_barrier);
  if (age && !hasChip(out, age)) {
    out.push(age);
  } else if (is_age_restricted && !out.some((c) => /21/.test(c))) {
    out.push('21+');
  }
  // LAF-181 (2026-12-05): ticket_link is a detail/share link, never a list
  // chip. Offering tags that are exactly ticket/tickets stay filtered above.
  return out;
}

/**
 * Desktop compact list: same labels as mobile — genres (when any) →
 * offerings → age. Offerings that repeat a genre are skipped. Owner
 * 2026-12-11: compact list should show genre chips too.
 */
export function buildDesktopListChips(input: BuildListChipsInput): string[] {
  return buildMobileListChips(input);
}

/**
 * Genres (when any) → offerings, case-insensitive dedupe.
 * No age — used by flyer-card sparkle row and anywhere that wants the same
 * tag set as list chips without the age tail (LAF-158).
 */
export function buildGenreOfferingChips(input: BuildListChipsInput): string[] {
  const genres = splitChipField(input.genres);
  const offerings = filterOfferingTags(splitChipField(input.offering));
  const chips = [...genres];
  for (const offering of offerings) {
    if (!hasChip(chips, offering)) chips.push(offering);
  }
  return chips;
}

/**
 * Mobile list: genres (when any) → offerings → age.
 * Offerings that already appeared as a genre are skipped so the row
 * does not show the same label twice.
 */
export function buildMobileListChips(input: BuildListChipsInput): string[] {
  return appendAge(buildGenreOfferingChips(input), input);
}
