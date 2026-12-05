// Run: npm test
//
// Overnight (Pacific hour < 5): Today’s list splits into "Earlier tonight"
// (prior calendar day still showing, including untimed) and the calendar
// day-name heading (events whose start day is today). LAF-177 / owner 2026-12.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  OVERNIGHT_CUTOFF_HOUR,
  earlierTonightTitle,
  isOvernightWindowHour,
  splitOvernightTodayEvents,
} from './overnightListSplit.ts';

const localIso = (y: number, m: number, d: number, h = 0, min = 0) => {
  const dt = new Date(y, m - 1, d, h, min, 0, 0);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}T${pad(dt.getHours())}:${pad(dt.getMinutes())}:00`;
};

const dayStart = (y: number, m: number, d: number) =>
  new Date(y, m - 1, d, 0, 0, 0, 0).getTime();

const ev = (
  id: number,
  name: string,
  start: string,
  extra: {
    start_time?: string | null;
    end_date?: string | null;
    end_time?: string | null;
    late?: boolean;
  } = {}
) =>
  ({
    id,
    name,
    start_date: start,
    start_time: extra.start_time ?? null,
    end_date: extra.end_date ?? null,
    end_time: extra.end_time ?? null,
    late: extra.late ?? false,
  }) as any;

// Saturday 2026-12-05 site calendar.
const saturdayMs = dayStart(2026, 12, 5);

test('OVERNIGHT_CUTOFF_HOUR matches API / FE 5 AM Pacific', () => {
  assert.equal(OVERNIGHT_CUTOFF_HOUR, 5);
});

test('isOvernightWindowHour is true before 5, false at/after', () => {
  assert.equal(isOvernightWindowHour(0), true);
  assert.equal(isOvernightWindowHour(2), true);
  assert.equal(isOvernightWindowHour(4), true);
  assert.equal(isOvernightWindowHour(5), false);
  assert.equal(isOvernightWindowHour(14), false);
});

test('earlierTonightTitle is plain English / Spanish (same day-header chrome)', () => {
  assert.equal(earlierTonightTitle(), 'Earlier tonight');
  assert.equal(earlierTonightTitle('en'), 'Earlier tonight');
  assert.equal(earlierTonightTitle('es'), 'Antes esta noche');
});

test('splitOvernightTodayEvents: prior calendar day → Earlier tonight', () => {
  const fridayNight = ev(1, 'club', localIso(2026, 12, 4, 22), {
    start_time: '10:00 PM',
  });
  const saturdayShow = ev(2, 'brunch', localIso(2026, 12, 5, 11), {
    start_time: '11:00 AM',
  });
  const { earlierTonight, calendarDay } = splitOvernightTodayEvents(
    [fridayNight, saturdayShow],
    saturdayMs
  );
  assert.deepEqual(
    earlierTonight.map((e) => e.name),
    ['club']
  );
  assert.deepEqual(
    calendarDay.map((e) => e.name),
    ['brunch']
  );
});

test('splitOvernightTodayEvents: untimed prior-day rows go to Earlier tonight', () => {
  // Date-only (null clock) still surviving the overnight floor — owner:
  // untimed that may still be ongoing belong under Earlier tonight.
  const untimedFriday = ev(3, 'date only night', localIso(2026, 12, 4, 0), {
    start_time: null,
  });
  const untimedSaturday = ev(4, 'date only today', localIso(2026, 12, 5, 0), {
    start_time: null,
  });
  const { earlierTonight, calendarDay } = splitOvernightTodayEvents(
    [untimedFriday, untimedSaturday],
    saturdayMs
  );
  assert.deepEqual(
    earlierTonight.map((e) => e.name),
    ['date only night']
  );
  assert.deepEqual(
    calendarDay.map((e) => e.name),
    ['date only today']
  );
});

test('splitOvernightTodayEvents: early-AM start on calendar today stays under day heading', () => {
  const twoAmSaturday = ev(5, 'after hours', localIso(2026, 12, 5, 0), {
    start_time: '2:00 AM',
  });
  const { earlierTonight, calendarDay } = splitOvernightTodayEvents(
    [twoAmSaturday],
    saturdayMs
  );
  assert.equal(earlierTonight.length, 0);
  assert.deepEqual(
    calendarDay.map((e) => e.name),
    ['after hours']
  );
});

test('splitOvernightTodayEvents: Late overnight end with Friday start stays Earlier tonight', () => {
  const notaAlta = ev(6, 'nota alta', localIso(2026, 12, 4, 23, 59), {
    start_time: '11:59 PM',
    end_date: localIso(2026, 12, 5, 0),
    end_time: 'Late',
    late: true,
  });
  const { earlierTonight, calendarDay } = splitOvernightTodayEvents(
    [notaAlta],
    saturdayMs
  );
  assert.deepEqual(
    earlierTonight.map((e) => e.name),
    ['nota alta']
  );
  assert.equal(calendarDay.length, 0);
});

test('splitOvernightTodayEvents preserves input order within each bucket', () => {
  const a = ev(10, 'a', localIso(2026, 12, 4, 20), { start_time: '8:00 PM' });
  const b = ev(11, 'b', localIso(2026, 12, 4, 22), { start_time: '10:00 PM' });
  const c = ev(12, 'c', localIso(2026, 12, 5, 10), { start_time: '10:00 AM' });
  const d = ev(13, 'd', localIso(2026, 12, 5, 18), { start_time: '6:00 PM' });
  const { earlierTonight, calendarDay } = splitOvernightTodayEvents(
    [a, c, b, d],
    saturdayMs
  );
  assert.deepEqual(
    earlierTonight.map((e) => e.name),
    ['a', 'b']
  );
  assert.deepEqual(
    calendarDay.map((e) => e.name),
    ['c', 'd']
  );
});
