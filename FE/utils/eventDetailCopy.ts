// Event detail view copy and small helpers. 2026-11-16: quiet accuracy
// disclaimer, no RSVP Details, no "found in bio" line, Instagram profile
// link for the source handle, Copy Event Link as the filled orange CTA.
// LAF-181 (2026-12-05): Tickets is a real sales-page link again when
// ticket_link is usable — not a list chip, not an Instagram fallback.

export const EVENT_DETAIL_DISCLAIMER_EN =
  'Some details may be incorrect, always confirm before you pull up.';

export const EVENT_DETAIL_DISCLAIMER_ES =
  'Algunos detalles pueden ser incorrectos, siempre confirma antes de ir.';

export function eventDetailDisclaimer(
  viewingLanguage: string | null | undefined
): string {
  return viewingLanguage === 'es'
    ? EVENT_DETAIL_DISCLAIMER_ES
    : EVENT_DETAIL_DISCLAIMER_EN;
}

// poster.user is usually "@handle"; Instagram URLs want the bare username.
export function instagramProfileUrl(
  handle: string | null | undefined
): string | null {
  if (!handle) return null;
  const username = handle.startsWith('@') ? handle.slice(1) : handle.trim();
  if (!username) return null;
  return `https://instagram.com/${username}`;
}

/**
 * Prefer a real ticket_link sales URL. Do not invent one from link_in_bio /
 * Instagram profile / orig_link (those were the historical dead ends).
 *
 * Returns a trimmed absolute http(s) URL, or null when the value is missing,
 * unparseable, or an Instagram post/profile URL (legacy extractor often wrote
 * the post URL into ticket_link; that is not a ticket sales page).
 */
export function resolveTicketSalesUrl(
  ticketLink?: string | null
): string | null {
  if (ticketLink == null) return null;
  let raw = String(ticketLink).trim();
  if (!raw) return null;

  if (!/^https?:\/\//i.test(raw)) {
    // Bare domains from older rows — only promote when they look like a host.
    if (/^[a-z0-9.-]+\.[a-z]{2,}([/:?#].*)?$/i.test(raw)) {
      raw = `https://${raw}`;
    } else {
      return null;
    }
  }

  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    return null;
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    return null;
  }

  const host = parsed.hostname.replace(/^www\./i, '').toLowerCase();
  // Instagram is the flyer source, not a ticket booth. Hiding the button is
  // better than opening a post/profile and calling it Tickets.
  if (
    host === 'instagram.com' ||
    host === 'instagr.am' ||
    host.endsWith('.instagram.com')
  ) {
    return null;
  }

  return parsed.toString();
}

/** Show Tickets only when resolveTicketSalesUrl finds a usable sales URL. */
export function shouldShowTicketDetailsButton(
  ticketLink?: string | null
): boolean {
  return resolveTicketSalesUrl(ticketLink) != null;
}

export function ticketDetailsLabel(
  viewingLanguage: string | null | undefined
): string {
  // Short label to match "View Original Post" outline CTAs (LAF-181).
  return viewingLanguage === 'es' ? 'Boletos' : 'Tickets';
}

export function copyEventLinkLabel(
  viewingLanguage: string | null | undefined
): string {
  return viewingLanguage === 'es'
    ? 'Copiar Link del Evento'
    : 'Copy Event Link';
}
