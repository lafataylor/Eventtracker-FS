// List-view chip labels for EventCard. Desktop stays offerings-only;
// mobile prepends genres when present (owner LAF-84, 2026-11-29).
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
  ticket_link?: string | null;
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

function appendAgeAndTickets(
  chips: string[],
  {
    age_barrier,
    is_age_restricted,
    ticket_link,
  }: BuildListChipsInput
): string[] {
  const out = [...chips];
  const age = firstToken(age_barrier);
  if (age && !hasChip(out, age)) {
    out.push(age);
  } else if (is_age_restricted && !out.some((c) => /21/.test(c))) {
    out.push('21+');
  }
  if (ticket_link && !hasChip(out, 'Tickets')) {
    out.push('Tickets');
  }
  return out;
}

/** Desktop list: offerings → age → Tickets. Genres stay out (subtitle only). */
export function buildDesktopListChips(input: BuildListChipsInput): string[] {
  // LAF-108: never surface ticket/tickets as an offering chip; the intentional
  // Tickets chip still comes from ticket_link via appendAgeAndTickets.
  return appendAgeAndTickets(
    filterOfferingTags(splitChipField(input.offering)),
    input
  );
}

/**
 * Genres (when any) → offerings, case-insensitive dedupe.
 * No age / Tickets — used by flyer-card sparkle row and anywhere that
 * wants the same tag set as list chips without the age/Tickets tail (LAF-158).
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
 * Mobile list: genres (when any) → offerings → age → Tickets.
 * Offerings that already appeared as a genre are skipped so the row
 * does not show the same label twice.
 */
export function buildMobileListChips(input: BuildListChipsInput): string[] {
  return appendAgeAndTickets(buildGenreOfferingChips(input), input);
}
