// Grid (board) and masonry cards: shortest readable date, month/day only.
// Owner 2026-12-13: 12/13, 12/3, 9/13, 9/3. No leading zeros, no year,
// no weekday. List and detail keep listDateStack / formatEventDateSpan.
//
// Parse the same way as listDateStack (new Date) so a tile on a city page
// stays on the same calendar day as the list row for that event.

export function formatImageTileDate(
  startDate: string | null | undefined
): string {
  if (startDate == null) return '';
  const raw = String(startDate).trim();
  if (!raw) return '';
  const date = new Date(raw);
  if (Number.isNaN(date.getTime())) return '';
  return `${date.getMonth() + 1}/${date.getDate()}`;
}
