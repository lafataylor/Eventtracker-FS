// LAF-108 (2026-11-30): "ticket"/"tickets" are never offering tags.
// Exact whole-tag match only — "tix" skipped (not common in stored data).
// List cards and EventDetails filter with this so old rows clean up on display;
// extraction mapping drops the same labels before they land in Event.offering.

const TICKET_OFFERING_TAGS = new Set(['ticket', 'tickets']);

/** True when a tag is exactly ticket/tickets (case-insensitive). */
export function isTicketOfferingTag(tag: string | null | undefined): boolean {
  if (tag == null) return false;
  return TICKET_OFFERING_TAGS.has(tag.trim().toLowerCase());
}

/** Drop ticket/tickets labels from a tag list (preserves order). */
export function filterOfferingTags(tags: string[]): string[] {
  return tags.filter((tag) => !isTicketOfferingTag(tag));
}
