import type { Event } from '../interface/objects/simpleObject';

// Inlined so node:test and tsc both resolve — same pattern as
// overnightListSplit / gridWeekStartTime (no cross-util imports).
const STORAGE_TIME_ZONE = 'America/Los_Angeles';

function storageCalendarDay(instant: Date): {
  year: number;
  month: number;
  day: number;
} {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: STORAGE_TIME_ZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(instant);
  const value = (type: Intl.DateTimeFormatPartTypes) =>
    Number(parts.find((p) => p.type === type)?.value ?? '');
  return { year: value('year'), month: value('month'), day: value('day') };
}

function zonedWallTimeMs(
  year: number,
  month: number,
  day: number,
  hour: number,
  minute: number,
  timeZone: string
): number {
  let utc = Date.UTC(year, month - 1, day, hour, minute, 0, 0);
  for (let i = 0; i < 4; i += 1) {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    }).formatToParts(new Date(utc));
    const value = (type: Intl.DateTimeFormatPartTypes) =>
      Number(parts.find((p) => p.type === type)?.value ?? '');
    let gotHour = value('hour');
    if (gotHour === 24) gotHour = 0;
    const asIfUtc = Date.UTC(
      value('year'),
      value('month') - 1,
      value('day'),
      gotHour,
      value('minute'),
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

const DAY_MS = 24 * 60 * 60 * 1000;
/** Longest run that is still shown on every one of its days (start day + 3). */
const SHORT_RUN_DAYS = 3;

export type OvernightEndHints = {
  endTime?: string | null;
  late?: boolean | null;
};

function calendarDayStart(d: Date) {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate(), 0, 0, 0, 0);
}

/** True when the end looks like "goes late / early morning", not a daytime close. */
export function isOvernightStyleEnd(
  endTime?: string | null,
  late?: boolean | null
): boolean {
  if (late === true) return true;
  const endTimeStr = endTime != null ? String(endTime).trim() : '';
  if (!endTimeStr) return false;
  if (/^late$/i.test(endTimeStr)) return true;

  const endTimeMatch = endTimeStr.match(/(\d+):(\d+)\s*(AM|PM)/i);
  if (!endTimeMatch) return false;
  let endHour = parseInt(endTimeMatch[1], 10);
  const period = endTimeMatch[3].toUpperCase();
  if (period === 'AM' && endHour === 12) endHour = 0;
  if (period === 'PM' && endHour !== 12) endHour += 12;
  return endHour < 5;
}

/**
 * Calendar end date for span membership and list/detail labels.
 * Collapses after-hours +1 day Late / before-5-AM ends to the start day
 * (LAF-83 / owner 2026-11-29). Returns null when there is no usable end.
 */
export function effectiveEndCalendarDate(
  start: Date,
  end: Date | null | undefined,
  hints: OvernightEndHints = {}
): Date | null {
  if (!end || Number.isNaN(end.getTime())) return null;
  if (Number.isNaN(start.getTime())) return end;

  const startDay = calendarDayStart(start);
  const endDay = calendarDayStart(end);
  const daysAfterOpening = Math.round(
    (endDay.getTime() - startDay.getTime()) / DAY_MS
  );

  if (
    daysAfterOpening === 1 &&
    isOvernightStyleEnd(hints.endTime, hints.late)
  ) {
    return startDay;
  }
  return endDay;
}

/** ISO-ish local midnight string for the effective end, or null. */
export function effectiveEndDateInput(
  startDate: string | null | undefined,
  endDate: string | null | undefined,
  hints: OvernightEndHints = {}
): string | null {
  if (!startDate) return null;
  const start = new Date(startDate);
  if (Number.isNaN(start.getTime())) return null;
  const endCandidate = endDate != null ? String(endDate).trim() : '';
  const parsedEnd = endCandidate ? new Date(endCandidate) : null;
  const effective = effectiveEndCalendarDate(start, parsedEnd, hints);
  if (!effective) return null;
  // Local Y-M-D so listDateStack / Date parsing stay on the calendar day
  // we chose (avoid UTC ISO shifting the day in other zones).
  const y = effective.getFullYear();
  const m = String(effective.getMonth() + 1).padStart(2, '0');
  const d = String(effective.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}T12:00:00`;
}

/** Inclusive calendar-day bounds in local time (start 00:00:00, end 23:59:59.999). */
export function getEventCalendarSpanMs(event: Event): { start: number; end: number } {
  const startRaw = new Date(event.start_date);
  const start = new Date(
    startRaw.getFullYear(),
    startRaw.getMonth(),
    startRaw.getDate(),
    0,
    0,
    0,
    0
  ).getTime();

  const endCandidate =
    event.end_date != null ? String(event.end_date).trim() : '';
  const parsedEnd = endCandidate ? new Date(endCandidate) : null;
  const hasValidEnd =
    parsedEnd != null && !Number.isNaN(parsedEnd.getTime());

  // Overnight / after-hours: Late or before 5 AM with exactly +1 calendar
  // day collapses to the start day (LAF-83). Replaces the older ungated
  // "end_time < 5 AM → roll back one day" so real multi-day runs that end
  // early morning keep every day in the short-run window.
  let endRaw = hasValidEnd ? (parsedEnd as Date) : startRaw;
  if (hasValidEnd) {
    const effective = effectiveEndCalendarDate(startRaw, parsedEnd, {
      endTime: event.end_time,
      late: event.late,
    });
    if (effective) endRaw = effective;
  }

  const end = new Date(
    endRaw.getFullYear(),
    endRaw.getMonth(),
    endRaw.getDate(),
    23,
    59,
    59,
    999
  ).getTime();

  // A run longer than a few days lists on its OPENING day only, the same
  // rule the API applies (event/views.py SHORT_RUN). A festival is a few
  // days; a multi-week "run" is a monthly programme flyer or an extraction
  // mistake, and painting it into every section its span overlaps put one
  // flyer in Today, Tomorrow, every weekday, Next Week and After Next Week
  // (owner, 2026-09-18: "the same Instagram posts again and again").
  const startDayEnd = new Date(
    startRaw.getFullYear(),
    startRaw.getMonth(),
    startRaw.getDate(),
    23,
    59,
    59,
    999
  ).getTime();
  // Counted in CALENDAR days, not elapsed hours: across a daylight-saving
  // change one local day lasts 23 or 25 hours, and measuring milliseconds
  // made a legitimate four-day festival an hour "too long" on the autumn
  // change, collapsing it to its opening day (review of PR #8). Rounding
  // the midnight-to-midnight difference absorbs the odd hour.
  const endDayStart = new Date(
    endRaw.getFullYear(),
    endRaw.getMonth(),
    endRaw.getDate(),
    0,
    0,
    0,
    0
  ).getTime();
  const daysAfterOpening = Math.round((endDayStart - start) / DAY_MS);
  if (daysAfterOpening > SHORT_RUN_DAYS) {
    return { start, end: startDayEnd };
  }

  if (end < start) {
    return {
      start,
      end: new Date(
        startRaw.getFullYear(),
        startRaw.getMonth(),
        startRaw.getDate(),
        23,
        59,
        59,
        999
      ).getTime(),
    };
  }
  return { start, end };
}

export function eventSpanOverlapsWindow(
  event: Event,
  windowStart: number,
  windowEnd: number
): boolean {
  const { start, end } = getEventCalendarSpanMs(event);
  return start <= windowEnd && end >= windowStart;
}

/** True when the event's start calendar day falls within [windowStart, windowEnd]. */
export function eventStartsInWindow(
  event: Event,
  windowStart: number,
  windowEnd: number
): boolean {
  const { start } = getEventCalendarSpanMs(event);
  return start >= windowStart && start <= windowEnd;
}

/** Parse free-text ``H:MM AM/PM``. Late / blank / junk → null (keep 5 AM floor). */
export function parseClockTime(
  endTime?: string | null
): { hour: number; minute: number } | null {
  if (endTime == null) return null;
  const text = String(endTime).trim();
  if (!text || /^late$/i.test(text)) return null;
  const match = text.match(/(\d+):(\d+)\s*(AM|PM)/i);
  if (!match) return null;
  let hour = parseInt(match[1], 10);
  const minute = parseInt(match[2], 10);
  const period = match[3].toUpperCase();
  if (period === 'AM' && hour === 12) hour = 0;
  if (period === 'PM' && hour !== 12) hour += 12;
  if (hour < 0 || hour > 23 || minute < 0 || minute > 59) return null;
  return { hour, minute };
}

/**
 * Epoch ms when a parseable clock end leaves public feeds / Today, or null.
 * Late / date-only → null so the overnight calendar floor stays the gate
 * (LAF-88 / owner 2026-11). Matches API ``event_clock_hide_after``.
 */
export function eventClockHideAfterMs(
  event: Event,
  timeZone?: string | null
): number | null {
  if (event.late === true) return null;
  const clock = parseClockTime(event.end_time);
  if (!clock) return null;
  const baseRaw = event.end_date || event.start_date;
  if (baseRaw == null || String(baseRaw).trim() === '') return null;
  const base = new Date(baseRaw);
  if (Number.isNaN(base.getTime())) return null;
  const zone = (timeZone || '').trim();
  if (zone) {
    // Flyer date is stored as Pacific midnight; the printed clock is wall
    // time in the city (owner 2026-12-31).
    const day = storageCalendarDay(base);
    return (
      zonedWallTimeMs(
        day.year,
        day.month,
        day.day,
        clock.hour,
        clock.minute,
        zone
      ) +
      60 * 60 * 1000
    );
  }
  const endInstant = new Date(
    base.getFullYear(),
    base.getMonth(),
    base.getDate(),
    clock.hour,
    clock.minute,
    0,
    0
  );
  return endInstant.getTime() + 60 * 60 * 1000;
}

/** False once a parseable clock end is at least one hour past. */
export function eventStillVisibleAfterEnd(
  event: Event,
  now: Date = new Date(),
  timeZone?: string | null
): boolean {
  const hideAfter = eventClockHideAfterMs(event, timeZone);
  if (hideAfter == null) return true;
  return now.getTime() < hideAfter;
}

function sameCalendarDay(a: Date, b: Date) {
  return (
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate()
  );
}

export type FormatEventDateSpanOptions = OvernightEndHints & {
  /** When true, start side includes weekday (card chrome). */
  includeStartWeekday?: boolean;
};

/**
 * Single day or "start – end" string. Collapses after-hours +1 day Late /
 * early-morning ends to the start day so NOTA ALTA is not "Sat – Sun".
 */
export function formatEventDateSpan(
  startDate: string | null | undefined,
  endDate: string | null | undefined,
  options: FormatEventDateSpanOptions = {}
): string {
  if (!startDate) return '';
  const start = new Date(startDate);
  if (Number.isNaN(start.getTime())) return '';

  const formattingOptions: Intl.DateTimeFormatOptions = {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  };
  const startOptions: Intl.DateTimeFormatOptions = options.includeStartWeekday
    ? { weekday: 'short', month: 'short', day: 'numeric' }
    : { month: 'short', day: 'numeric' };
  const fullOptions: Intl.DateTimeFormatOptions = options.includeStartWeekday
    ? { weekday: 'short', year: 'numeric', month: 'short', day: 'numeric' }
    : formattingOptions;

  const endCandidate = endDate != null ? String(endDate).trim() : '';
  const parsedEnd = endCandidate ? new Date(endCandidate) : null;
  const effectiveEnd = effectiveEndCalendarDate(start, parsedEnd, {
    endTime: options.endTime,
    late: options.late,
  });

  if (
    effectiveEnd &&
    !sameCalendarDay(start, effectiveEnd) &&
    effectiveEnd.getTime() > calendarDayStart(start).getTime()
  ) {
    const startPart = start.toLocaleDateString('en-US', startOptions);
    return `${startPart} – ${effectiveEnd.toLocaleDateString('en-US', fullOptions)}`;
  }

  return start.toLocaleDateString('en-US', fullOptions);
}

/** True when effective calendar end is after the start day (not overnight collapse). */
export function isMultiDaySpanEvent(event: Event): boolean {
  const start = new Date(event.start_date);
  if (Number.isNaN(start.getTime())) return false;
  const endCandidate =
    event.end_date != null ? String(event.end_date).trim() : '';
  if (!endCandidate) return false;
  const parsedEnd = new Date(endCandidate);
  if (Number.isNaN(parsedEnd.getTime())) return false;
  const effective = effectiveEndCalendarDate(start, parsedEnd, {
    endTime: event.end_time,
    late: event.late,
  });
  if (!effective) return false;
  return !sameCalendarDay(start, effective);
}

/**
 * Epoch ms of a parseable clock end that falls on the section day, or null.
 * Late / blank / junk → null. Clock is applied on end_date's calendar day
 * when present, else start_date's.
 */
export function clockEndOnDayMs(
  event: Event,
  dayStartMs: number
): number | null {
  if (event.late === true) return null;
  const clock = parseClockTime(event.end_time);
  if (!clock) return null;
  const baseRaw = event.end_date || event.start_date;
  if (baseRaw == null || String(baseRaw).trim() === '') return null;
  const base = new Date(baseRaw);
  if (Number.isNaN(base.getTime())) return null;
  const endInstant = new Date(
    base.getFullYear(),
    base.getMonth(),
    base.getDate(),
    clock.hour,
    clock.minute,
    0,
    0
  );
  const sectionDay = calendarDayStart(new Date(dayStartMs));
  if (!sameCalendarDay(endInstant, sectionDay)) return null;
  return endInstant.getTime();
}

/** Missing / Late ends sort after any parseable clock that day. */
function comparableEndMs(event: Event, dayStartMs: number): number {
  const clock = clockEndOnDayMs(event, dayStartMs);
  if (clock != null) return clock;
  return dayStartMs + 24 * 60 * 60 * 1000 - 1;
}

function startMs(event: Event): number {
  const t = new Date(event.start_date).getTime();
  return Number.isNaN(t) ? 0 : t;
}

/**
 * Order a single-day section: same-day / overnight-as-one-night first,
 * multi-day spans after. Exception: a spanning event with a parseable clock
 * end that day earlier than another event's end ranks by end (midday or
 * evening finish above a later / Late / blank end). LAF-94 / owner OK
 * 2026-11-29. #95 midday-only gate reverted 2026-11-30 — false evening
 * ends belong in extraction (dual starts), not day-list demotion.
 */
export function sortDayListEvents(
  events: Event[],
  dayStartMs: number
): Event[] {
  const decorated = events.map((event, index) => ({ event, index }));
  decorated.sort((a, b) => {
    const aSpan = isMultiDaySpanEvent(a.event);
    const bSpan = isMultiDaySpanEvent(b.event);
    const aClock = clockEndOnDayMs(a.event, dayStartMs);
    const bClock = clockEndOnDayMs(b.event, dayStartMs);

    if (aSpan && !bSpan && aClock != null) {
      const aEnd = aClock;
      const bEnd = comparableEndMs(b.event, dayStartMs);
      if (aEnd < bEnd) return aEnd - bEnd;
    }
    if (bSpan && !aSpan && bClock != null) {
      const bEnd = bClock;
      const aEnd = comparableEndMs(a.event, dayStartMs);
      if (bEnd < aEnd) return aEnd - bEnd;
    }

    if (aSpan !== bSpan) return aSpan ? 1 : -1;

    if (aClock != null && bClock != null && aClock !== bClock) {
      return aClock - bClock;
    }
    const byStart = startMs(a.event) - startMs(b.event);
    if (byStart !== 0) return byStart;
    return a.index - b.index;
  });
  return decorated.map((d) => d.event);
}
