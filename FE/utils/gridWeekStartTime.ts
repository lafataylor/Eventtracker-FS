// Grid (board) cards: this week's events show the start clock instead of
// the short M/D date. Owner 2026-12-20: calendar week in America/Los_Angeles,
// ending Sunday. Next Monday onward keeps the date the grid already shows.
// No start time keeps the date. Masonry, list, and admin stay on their
// existing date chrome.
//
// Clock style (owner 2026-12-20): drop :00, so 7:00 PM is "7p". Keep
// minutes when they are not zero: "7:15p". Lowercase a/p, never AM/PM,
// never an end time. Masonry uses this same clock only if it already
// shows a time; today masonry still shows the short date.
//
// Pure helpers only (no cross-util imports) so node:test and `tsc --noEmit`
// both resolve — same pattern as overnightListSplit / cityRegion.

const SITE_TIME_ZONE = 'America/Los_Angeles';

const SITE_WEEKDAY_NAMES: readonly string[] = [
  'Sunday',
  'Monday',
  'Tuesday',
  'Wednesday',
  'Thursday',
  'Friday',
  'Saturday',
];

function partValue(
  parts: Intl.DateTimeFormatPart[],
  type: Intl.DateTimeFormatPartTypes
): string {
  return parts.find((p) => p.type === type)?.value ?? '';
}

function siteCalendarParts(now: Date, timeZone: string = SITE_TIME_ZONE): {
  year: number;
  month: number;
  day: number;
  dayOfWeek: number;
} {
  const zone = (timeZone || '').trim() || SITE_TIME_ZONE;
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: zone,
    weekday: 'long',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(now);

  const year = Number(partValue(parts, 'year'));
  const month = Number(partValue(parts, 'month'));
  const day = Number(partValue(parts, 'day'));
  const weekdayName = partValue(parts, 'weekday');
  const dayOfWeek = SITE_WEEKDAY_NAMES.indexOf(weekdayName);
  if (dayOfWeek < 0) {
    throw new Error(`Unexpected weekday from ${zone}: ${weekdayName}`);
  }
  return { year, month, day, dayOfWeek };
}

function calendarKey(year: number, month: number, day: number): number {
  return year * 10000 + month * 100 + day;
}

function addCalendarDays(
  year: number,
  month: number,
  day: number,
  days: number
): { year: number; month: number; day: number } {
  const utc = new Date(Date.UTC(year, month - 1, day + days));
  return {
    year: utc.getUTCFullYear(),
    month: utc.getUTCMonth() + 1,
    day: utc.getUTCDate(),
  };
}

/** Same short M/D as formatImageTileDate (grid/masonry, owner 2026-12-13). */
function shortTileDate(startDate: string | null | undefined): string {
  if (startDate == null) return '';
  const raw = String(startDate).trim();
  if (!raw) return '';
  const date = new Date(raw);
  if (Number.isNaN(date.getTime())) return '';
  return `${date.getMonth() + 1}/${date.getDate()}`;
}

/** Grid/masonry clock: "7p", "7:15p", "9:30a". Drops :00. */
function compactStartClock(time: string | null | undefined): string {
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
  if (minute === '00') {
    return `${hour}${meridian}`;
  }
  return `${hour}:${minute}${meridian}`;
}

/** Both starts on this week's grid (owner 2026-12-20). */
function compactStartClocks(
  time: string | null | undefined,
  secondStartTime?: string | null
): string {
  const first = compactStartClock(time);
  const second = compactStartClock(secondStartTime);
  if (first && second && first !== second) {
    return `${first} & ${second}`;
  }
  return first;
}

/** Sunday that ends the site week containing `now`. Sunday itself is that day. */
function thisSundayKey(now: Date, timeZone: string = SITE_TIME_ZONE): number {
  const today = siteCalendarParts(now, timeZone);
  const daysUntilSunday = today.dayOfWeek === 0 ? 0 : 7 - today.dayOfWeek;
  const sunday = addCalendarDays(
    today.year,
    today.month,
    today.day,
    daysUntilSunday
  );
  return calendarKey(sunday.year, sunday.month, sunday.day);
}

function eventSiteDayKey(startDate: string | null | undefined): number | null {
  if (startDate == null) return null;
  const raw = String(startDate).trim();
  if (!raw) return null;
  const date = new Date(raw);
  if (Number.isNaN(date.getTime())) return null;
  const parts = siteCalendarParts(date);
  return calendarKey(parts.year, parts.month, parts.day);
}

/**
 * Grid card date slot: start clock when the event's stored flyer date is
 * today through this Sunday and a start time parses; otherwise the short
 * M/D date. `timeZone` is the city page clock for "today" / this Sunday;
 * the event day key stays Pacific because flyer dates are stored there.
 */
export function formatGridCardDateOrTime(
  startDate: string | null | undefined,
  startTime: string | null | undefined,
  now: Date = new Date(),
  secondStartTime?: string | null,
  timeZone?: string | null
): string {
  const dateLabel = shortTileDate(startDate);
  const eventKey = eventSiteDayKey(startDate);
  if (eventKey == null) return dateLabel;

  const zone = (timeZone || '').trim() || SITE_TIME_ZONE;
  const today = siteCalendarParts(now, zone);
  const todayKey = calendarKey(today.year, today.month, today.day);
  if (eventKey < todayKey || eventKey > thisSundayKey(now, zone)) {
    return dateLabel;
  }

  const clock = compactStartClocks(startTime, secondStartTime);
  return clock || dateLabel;
}
