// Grid / masonry cards only (LAF-279, owner 2026-12-13): venue sits on
// the line under the title, so a title that repeats that venue would
// show the same name twice. Strip the shown venue from the tile title.
// List and detail keep the stored title.
//
// If the title is only the venue, keep it so the card is not blank.

// 2026-12-14: live CDMX tiles kept a leftover Spanish "en" after the
// venue was stripped ("Las Potrancas en" / Baldío). Drop whole-word
// "en" the same way as leftover "at" / "in". Leading \\b so a name
// that merely ends in "en" (Open, Bien) is not chewed. aroundGap is
// case-insensitive, so leftover "EN" is dropped too.
const CONNECTOR = '(?:@|at\\b|in\\b|\\ben\\b|·|\\||:|–|—|-)';
const VENUE_GAP = '\u0000';

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function venuePattern(venue: string): RegExp {
  const escaped = escapeRegExp(venue).replace(/\s+/g, '\\s+');
  // Word edges so "Echo" does not chew "Echoes". Multi-word names keep
  // their internal spaces (flexible whitespace).
  return new RegExp(`(?<![A-Za-z0-9])${escaped}(?![A-Za-z0-9])`, 'gi');
}

export function trimVenueFromImageTileTitle(
  title: string,
  venueShown: string
): string {
  const original = title ?? '';
  const venue = (venueShown ?? '').trim();
  if (!venue) return original;

  const trimmed = original.trim();
  if (!trimmed) return original;
  if (trimmed.toLowerCase() === venue.toLowerCase()) {
    return original;
  }

  const pattern = venuePattern(venue);
  if (!pattern.test(trimmed)) return original;
  pattern.lastIndex = 0;

  // Mark each venue hit, then drop connectors that sat against that
  // gap ("Night at \0", "\0: Session"). Leave hyphens elsewhere alone
  // so "Rock-n-Roll at Lodge Room" stays "Rock-n-Roll".
  const marked = trimmed.replace(pattern, VENUE_GAP);
  const aroundGap = new RegExp(
    `(?:\\s*${CONNECTOR}\\s*)*${VENUE_GAP}(?:\\s*${CONNECTOR}\\s*)*`,
    'gi'
  );
  const cleaned = marked.replace(aroundGap, ' ').replace(/\s+/g, ' ').trim();
  if (!cleaned) return original;
  return cleaned;
}
