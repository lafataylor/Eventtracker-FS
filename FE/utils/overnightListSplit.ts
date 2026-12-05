// Overnight Today list: prior calendar day under "Earlier tonight", calendar
// today under the day-name heading. Pacific hour < 5 matches API
// OVERNIGHT_CUTOFF_HOUR / FE currentTimeHour < 5 (LAF-177 / owner 2026-12).
//
// Pure helpers only (no cross-util imports) so node:test and `tsc --noEmit`
// both resolve — same pattern as cityRegion inlining slug helpers.

import type { Event } from '../interface/objects/simpleObject';

/** Same switch as API event.views.OVERNIGHT_CUTOFF_HOUR. */
export const OVERNIGHT_CUTOFF_HOUR = 5;

/** True while the city page keeps yesterday under the overnight Today window. */
export function isOvernightWindowHour(hour: number): boolean {
  return hour < OVERNIGHT_CUTOFF_HOUR;
}

/** Day-header title for the prior-night spillover section (same chrome as "Saturday"). */
export function earlierTonightTitle(language?: string): string {
  return language === 'es' ? 'Antes esta noche' : 'Earlier tonight';
}

export type OvernightTodaySplit = {
  earlierTonight: Event[];
  calendarDay: Event[];
};

/** Local calendar midnight ms for an event's start_date (NaN start → 0). */
function eventStartDayMs(event: Event): number {
  const startRaw = new Date(event.start_date);
  if (Number.isNaN(startRaw.getTime())) return 0;
  return new Date(
    startRaw.getFullYear(),
    startRaw.getMonth(),
    startRaw.getDate(),
    0,
    0,
    0,
    0
  ).getTime();
}

/**
 * Bucket Today’s overnight list by calendar start day.
 *
 * `todayStartMs` is site-calendar midnight (from siteCalendarDate()).
 * Prior-day rows (including untimed / date-only that may still be ongoing)
 * → earlierTonight. Rows whose start calendar day is today → calendarDay.
 * Order within each bucket matches the input order.
 */
export function splitOvernightTodayEvents(
  events: Event[],
  todayStartMs: number
): OvernightTodaySplit {
  const earlierTonight: Event[] = [];
  const calendarDay: Event[] = [];

  for (const event of events) {
    if (eventStartDayMs(event) < todayStartMs) {
      earlierTonight.push(event);
    } else {
      calendarDay.push(event);
    }
  }

  return { earlierTonight, calendarDay };
}
