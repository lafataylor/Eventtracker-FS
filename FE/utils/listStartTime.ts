// Mobile list date column: start clock only, compact meridian.
// Owner 2026-12-05 / LAF-189 — show "10:00p" / "9:30a", never "pm"/"am"
// and never an end time on this chrome.

export function formatMobileListStartTime(time: string | null | undefined) {
  if (!time || time === '...') {
    return '';
  }

  const match = String(time).match(/(\d+):(\d+)\s*(AM|PM)/i);
  if (!match) {
    return '';
  }

  const hour = parseInt(match[1], 10);
  const minute = match[2];
  const meridian = match[3].charAt(0).toLowerCase();
  return `${hour}:${minute}${meridian}`;
}
