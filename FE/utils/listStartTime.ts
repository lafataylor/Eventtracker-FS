// Mobile list date column: start clock only, compact meridian.
// Owner 2026-12-05 / LAF-189 — "10p" / "9:30a", never "pm"/"am"
// and never an end time on this chrome.
// LAF-196: omit :00 minutes (9:00p → 9p); keep non-zero minutes (7:30p).

export function formatMobileListStartTime(time: string | null | undefined) {
  if (!time || time === '...') {
    return '';
  }

  const match = String(time).match(/(\d+):(\d+)\s*(AM|PM)/i);
  if (!match) {
    return '';
  }

  const hour = parseInt(match[1], 10);
  const minute = parseInt(match[2], 10);
  const meridian = match[3].charAt(0).toLowerCase();
  if (minute === 0) {
    return `${hour}${meridian}`;
  }
  return `${hour}:${String(minute).padStart(2, '0')}${meridian}`;
}
