// Mobile list date column: start clock only, compact meridian.
// Owner 2026-12-05 / LAF-189 — show "10:00p" / "9:30a", never "pm"/"am"
// and never an end time on this chrome.

function parseClock(time: string | null | undefined) {
  if (!time || time === '...') {
    return null;
  }
  const match = String(time).match(/(\d+):(\d+)\s*(AM|PM)/i);
  if (!match) {
    return null;
  }
  return {
    hour: parseInt(match[1], 10),
    minute: match[2],
    period: match[3].toUpperCase(),
  };
}

function joinStarts(first: string, second: string) {
  if (first && second && first !== second) {
    return `${first} & ${second}`;
  }
  return first || second || '';
}

export function formatMobileListStartTime(
  time: string | null | undefined,
  secondStartTime?: string | null
) {
  const firstClock = parseClock(time);
  const secondClock = parseClock(secondStartTime);
  const first = firstClock
    ? `${firstClock.hour}:${firstClock.minute}${firstClock.period.charAt(0).toLowerCase()}`
    : '';
  const second = secondClock
    ? `${secondClock.hour}:${secondClock.minute}${secondClock.period.charAt(0).toLowerCase()}`
    : '';
  return joinStarts(first, second);
}

/** Desktop list / detail clocks: "6:00 PM & 9:00 PM". */
export function formatListStartTimes(
  time: string | null | undefined,
  secondStartTime?: string | null
) {
  const firstClock = parseClock(time);
  const secondClock = parseClock(secondStartTime);
  const first = firstClock
    ? `${firstClock.hour}:${firstClock.minute} ${firstClock.period}`
    : '';
  const second = secondClock
    ? `${secondClock.hour}:${secondClock.minute} ${secondClock.period}`
    : '';
  return joinStarts(first, second);
}
