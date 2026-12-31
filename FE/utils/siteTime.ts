// Site calendar day is America/Los_Angeles — same as Django TIME_ZONE.
// That zone is the storage clock for flyer dates. A city page may pass
// that city's IANA zone so "today", weekday labels, and the 5 AM hour
// follow the city on the page (owner 2026-12-31). SSR hosts often run
// UTC; without an explicit zone, Date#getDay() and weekday labels
// disagree with a Pacific browser and React hydrates "(Tuesday)" vs
// "(Monday)" on EventsSection. 2026-11-17.

export const SITE_TIME_ZONE = 'America/Los_Angeles';

export const SITE_WEEKDAY_NAMES: readonly string[] = [
  'Sunday',
  'Monday',
  'Tuesday',
  'Wednesday',
  'Thursday',
  'Friday',
  'Saturday',
];

export type SiteCalendarParts = {
  year: number;
  month: number; // 1–12
  day: number;
  hour: number; // 0–23
  minute: number; // 0–59
  dayOfWeek: number; // 0 = Sunday … 6 = Saturday
  weekdayName: string;
};

function partValue(
  parts: Intl.DateTimeFormatPart[],
  type: Intl.DateTimeFormatPartTypes
): string {
  return parts.find((p) => p.type === type)?.value ?? '';
}

function resolveTimeZone(timeZone?: string | null): string {
  const zone = (timeZone || '').trim();
  return zone || SITE_TIME_ZONE;
}

/** Calendar parts for `now` in `timeZone` (default: storage / Pacific). */
export function getSiteCalendarParts(
  now: Date = new Date(),
  timeZone?: string | null
): SiteCalendarParts {
  const zone = resolveTimeZone(timeZone);
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: zone,
    weekday: 'long',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(now);

  const year = Number(partValue(parts, 'year'));
  const month = Number(partValue(parts, 'month'));
  const day = Number(partValue(parts, 'day'));
  let hour = Number(partValue(parts, 'hour'));
  const minute = Number(partValue(parts, 'minute'));
  // Some engines emit 24 for midnight under h23; treat as 0.
  if (hour === 24) hour = 0;

  const weekdayName = partValue(parts, 'weekday');
  const dayOfWeek = SITE_WEEKDAY_NAMES.indexOf(weekdayName);
  if (dayOfWeek < 0) {
    throw new Error(`Unexpected weekday from ${zone}: ${weekdayName}`);
  }

  return { year, month, day, hour, minute, dayOfWeek, weekdayName };
}

/** Local Date at calendar midnight (Y/M/D from the chosen zone, wall clock of the runtime). */
export function siteCalendarDate(
  now: Date = new Date(),
  timeZone?: string | null
): Date {
  const { year, month, day } = getSiteCalendarParts(now, timeZone);
  return new Date(year, month - 1, day, 0, 0, 0, 0);
}

/** Parenthetical section label, e.g. "(Monday)". */
export function siteWeekdaySubtitle(dayOfWeek: number): string {
  return `(${SITE_WEEKDAY_NAMES[dayOfWeek]})`;
}

/**
 * UTC epoch ms for a wall clock in `timeZone`. Used to hide a flyer end
 * time on the city's clock without converting the printed time.
 */
export function zonedWallTimeMs(
  year: number,
  month: number,
  day: number,
  hour: number,
  minute: number,
  timeZone?: string | null
): number {
  const zone = resolveTimeZone(timeZone);
  let utc = Date.UTC(year, month - 1, day, hour, minute, 0, 0);
  for (let i = 0; i < 4; i += 1) {
    const parts = getSiteCalendarParts(new Date(utc), zone);
    const asIfUtc = Date.UTC(
      parts.year,
      parts.month - 1,
      parts.day,
      parts.hour,
      parts.minute,
      0,
      0
    );
    const wanted = Date.UTC(year, month - 1, day, hour, minute, 0, 0);
    const delta = wanted - asIfUtc;
    if (delta === 0) break;
    utc += delta;
  }
  return utc;
}
