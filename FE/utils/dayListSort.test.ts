// Run: npm test   (node --test, TypeScript stripped natively; no test framework)
//
// Day lists (Today / Tomorrow / weekday): same-day and overnight-as-one-night
// events before multi-day spans. Exception: a spanning event with a parseable
// clock end that day can rank by end so a midday or evening finish sits above
// a later / Late / blank end. LAF-94 / owner OK 2026-11-29. #95 midday-only
// demote reverted 2026-11-30 (dual-start misparse belongs in extraction).
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  isMultiDaySpanEvent,
  clockEndOnDayMs,
  sortDayListEvents,
} from './eventDateSpan.ts';

const dayStart = (y: number, m: number, d: number) =>
  new Date(y, m - 1, d, 0, 0, 0, 0).getTime();

const localIso = (y: number, m: number, d: number, h = 0, min = 0) => {
  const dt = new Date(y, m - 1, d, h, min, 0, 0);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}T${pad(dt.getHours())}:${pad(dt.getMinutes())}:00`;
};

const ev = (
  id: number,
  name: string,
  start: string,
  end: string | null,
  extra: { end_time?: string | null; late?: boolean | null } = {}
) =>
  ({
    id,
    name,
    start_date: start,
    end_date: end,
    end_time: extra.end_time ?? null,
    late: extra.late ?? false,
  }) as any;

test('isMultiDaySpanEvent is false for same-day and overnight-as-one-night', () => {
  const sameDay = ev(1, 'club', localIso(2026, 11, 29, 22), null);
  assert.equal(isMultiDaySpanEvent(sameDay), false);

  const overnight = ev(
    2,
    'nota alta',
    localIso(2026, 11, 28, 23, 59),
    localIso(2026, 11, 29),
    { end_time: 'Late', late: true }
  );
  assert.equal(isMultiDaySpanEvent(overnight), false);

  const earlyAm = ev(
    3,
    'after hours',
    localIso(2026, 11, 28, 22),
    localIso(2026, 11, 29),
    { end_time: '2:00 AM' }
  );
  assert.equal(isMultiDaySpanEvent(earlyAm), false);
});

test('isMultiDaySpanEvent is true for a real short multi-day run', () => {
  const festival = ev(
    4,
    'festival',
    localIso(2026, 11, 27, 18),
    localIso(2026, 11, 29, 23),
    { end_time: '11:00 PM' }
  );
  assert.equal(isMultiDaySpanEvent(festival), true);
});

test('clockEndOnDayMs returns that day\'s parseable end, else null', () => {
  const sunday = dayStart(2026, 11, 29);
  const midday = ev(
    5,
    'day party',
    localIso(2026, 11, 27, 12),
    localIso(2026, 11, 29, 14),
    { end_time: '2:00 PM' }
  );
  const endMs = clockEndOnDayMs(midday, sunday);
  assert.equal(endMs, new Date(2026, 10, 29, 14, 0, 0, 0).getTime());

  const lateNight = ev(
    6,
    'club',
    localIso(2026, 11, 29, 22),
    localIso(2026, 11, 29),
    { end_time: 'Late', late: true }
  );
  assert.equal(clockEndOnDayMs(lateNight, sunday), null);

  // End clock is on Sunday; Saturday's list has no clock end that day.
  assert.equal(clockEndOnDayMs(midday, dayStart(2026, 11, 28)), null);
});

test('same-day / overnight nights sort before multi-day spans', () => {
  const sunday = dayStart(2026, 11, 29);
  // start_date_asc would put the Fri-open festival first.
  const festival = ev(
    10,
    'festival',
    localIso(2026, 11, 27, 18),
    localIso(2026, 11, 29, 23),
    { end_time: 'Late', late: true }
  );
  const club = ev(
    11,
    'club night',
    localIso(2026, 11, 29, 22),
    null,
    { end_time: 'Late', late: true }
  );
  const overnight = ev(
    12,
    'after hours',
    localIso(2026, 11, 29, 23, 59),
    localIso(2026, 11, 30),
    { end_time: 'Late', late: true }
  );

  const sorted = sortDayListEvents([festival, club, overnight], sunday);
  assert.deepEqual(
    sorted.map((e) => e.name),
    ['club night', 'after hours', 'festival']
  );
});

test('spanning midday clock end can sit above a later same-day end', () => {
  const sunday = dayStart(2026, 11, 29);
  const middaySpan = ev(
    20,
    'fest ends midday',
    localIso(2026, 11, 27, 12),
    localIso(2026, 11, 29, 14),
    { end_time: '2:00 PM' }
  );
  const evening = ev(
    21,
    'evening club',
    localIso(2026, 11, 29, 21),
    localIso(2026, 11, 29),
    { end_time: '11:00 PM' }
  );
  const lateOnly = ev(
    22,
    'goes late',
    localIso(2026, 11, 29, 22),
    null,
    { end_time: 'Late', late: true }
  );

  const sorted = sortDayListEvents(
    [evening, lateOnly, middaySpan],
    sunday
  );
  assert.deepEqual(
    sorted.map((e) => e.name),
    ['fest ends midday', 'evening club', 'goes late']
  );
});

test('span without a clock end that day stays after singles', () => {
  const sunday = dayStart(2026, 11, 29);
  const midRun = ev(
    30,
    'festival mid-run',
    localIso(2026, 11, 28, 18),
    localIso(2026, 11, 30, 23),
    { end_time: '11:00 PM' }
  );
  const club = ev(31, 'club', localIso(2026, 11, 29, 22), null);

  const sorted = sortDayListEvents([midRun, club], sunday);
  assert.deepEqual(
    sorted.map((e) => e.name),
    ['club', 'festival mid-run']
  );
});

test('evening clock end on a span ranks above same-day Late/blank (#76)', () => {
  // Real clock ends (any hour) keep the LAF-94 exception. #95 wrongly demoted
  // evening ends; owner restored ranking and fixed dual-start extraction
  // instead (BTTRFLY's 9:30 was a second start, not an end).
  const tuesday = dayStart(2026, 12, 1);
  const jazzRun = ev(
    77641,
    'jazz run ends 9:30',
    '2026-11-30T00:00:00-08:00',
    '2026-12-01T00:00:00-08:00',
    { end_time: '09:30 PM' }
  );
  const lateNight = ev(
    50,
    'same-day Late',
    localIso(2026, 12, 1, 22),
    null,
    { end_time: 'Late', late: true }
  );
  const blank = ev(51, 'same-day blank', localIso(2026, 12, 1, 21), null);

  assert.equal(isMultiDaySpanEvent(jazzRun), true);
  assert.ok(clockEndOnDayMs(jazzRun, tuesday) != null);

  const sorted = sortDayListEvents([jazzRun, lateNight, blank], tuesday);
  assert.deepEqual(
    sorted.map((e) => e.name),
    ['jazz run ends 9:30', 'same-day blank', 'same-day Late']
  );
});

test('span with no clock end stays after Late peers (misparsed dual start gone)', () => {
  // After dual-start extraction fix: two flyer clocks → start_time only,
  // end_time null → span demotes behind same-day nights as #76 base rule.
  const tuesday = dayStart(2026, 12, 1);
  const dualStartSpan = ev(
    77641,
    'BTTRFLY dual starts',
    '2026-11-30T00:00:00-08:00',
    '2026-12-01T00:00:00-08:00',
    { end_time: null }
  );
  const lateNight = ev(
    50,
    'same-day Late',
    localIso(2026, 12, 1, 22),
    null,
    { end_time: 'Late', late: true }
  );

  assert.equal(isMultiDaySpanEvent(dualStartSpan), true);
  assert.equal(clockEndOnDayMs(dualStartSpan, tuesday), null);

  const sorted = sortDayListEvents([dualStartSpan, lateNight], tuesday);
  assert.deepEqual(
    sorted.map((e) => e.name),
    ['same-day Late', 'BTTRFLY dual starts']
  );
});

test('sortDayListEvents is stable for equal keys (keeps input order)', () => {
  const sunday = dayStart(2026, 11, 29);
  const a = ev(40, 'a', localIso(2026, 11, 29, 20), null);
  const b = ev(41, 'b', localIso(2026, 11, 29, 21), null);
  const sorted = sortDayListEvents([a, b], sunday);
  assert.deepEqual(
    sorted.map((e) => e.name),
    ['a', 'b']
  );
});
