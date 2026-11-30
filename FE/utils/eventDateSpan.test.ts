// Run: npm test   (node --test, TypeScript stripped natively; no test framework)
//
// Which day sections an event appears in. Owner, 2026-09-18: the same flyer
// "again and again". The monthly programme flyers (Attika, Savaya) are stored
// as multi-WEEK runs (Sep 17 to Oct 10), and the pages paint an event into
// every day section its span overlaps, so one flyer filled Today, Tomorrow,
// every weekday, Next Week and After Next Week. The API already lists a run
// longer than three days on its opening day only; the pages must agree.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  eventSpanOverlapsWindow,
  effectiveEndCalendarDate,
  eventStillVisibleAfterEnd,
  formatEventDateSpan,
  getEventCalendarSpanMs,
  isOvernightStyleEnd,
  parseClockTime,
} from './eventDateSpan.ts';

const at = (y: number, m: number, d: number, h = 22) => new Date(y, m - 1, d, h, 0, 0).toISOString();
const dayWindow = (y: number, m: number, d: number): [number, number] => [
  new Date(y, m - 1, d, 0, 0, 0, 0).getTime(),
  new Date(y, m - 1, d, 23, 59, 59, 999).getTime(),
];
const ev = (
  start: string,
  end: string | null,
  extra: { end_time?: string | null; late?: boolean } = {}
) =>
  ({
    start_date: start,
    end_date: end,
    end_time: extra.end_time ?? null,
    late: extra.late ?? false,
  }) as any;

test('a multi-week run appears on its opening day only', () => {
  const programme = ev(at(2026, 9, 17), at(2026, 10, 10));
  assert.equal(eventSpanOverlapsWindow(programme, ...dayWindow(2026, 9, 17)), true);
  assert.equal(eventSpanOverlapsWindow(programme, ...dayWindow(2026, 9, 18)), false);
  assert.equal(eventSpanOverlapsWindow(programme, ...dayWindow(2026, 10, 1)), false);
});

test('a three-day festival still appears on each of its days', () => {
  const festival = ev(at(2026, 9, 18, 18), at(2026, 9, 20, 23));
  for (const d of [18, 19, 20]) assert.equal(eventSpanOverlapsWindow(festival, ...dayWindow(2026, 9, d)), true);
  assert.equal(eventSpanOverlapsWindow(festival, ...dayWindow(2026, 9, 21)), false);
});

test('a single night is a single day', () => {
  const night = ev(at(2026, 9, 18), null);
  const span = getEventCalendarSpanMs(night);
  assert.equal(new Date(span.start).getDate(), 18);
  assert.equal(new Date(span.end).getDate(), 18);
});

// Review of PR #8: the long-run check measured elapsed MILLISECONDS against
// fixed 24-hour days. Across a daylight-saving fall-back one local day lasts
// 25 hours, so a legitimate four-day festival measured an hour too long and
// collapsed to its opening day. The rule is about calendar days.
test('a four-day festival across the autumn clock change still appears on each day', () => {
  // US clocks fall back on Sunday 2026-11-01. The test script pins TZ.
  assert.equal(new Date(2026, 10, 1, 12).getTimezoneOffset() > new Date(2026, 9, 30, 12).getTimezoneOffset(), true,
    'this test needs a timezone with a fall-back on 2026-11-01 (npm test sets TZ=America/Los_Angeles)');
  const festival = ev(at(2026, 10, 30, 18), at(2026, 11, 2, 23));
  for (const [m, d] of [[10, 30], [10, 31], [11, 1], [11, 2]]) {
    assert.equal(eventSpanOverlapsWindow(festival, ...dayWindow(2026, m, d)), true, `missing on ${m}/${d}`);
  }
});

test('a five-day run across the spring clock change still collapses', () => {
  // Spring forward (2027-03-14) makes a day 23 hours; five calendar days
  // must still count as five.
  const run = ev(at(2027, 3, 12, 18), at(2027, 3, 16, 23));
  assert.equal(eventSpanOverlapsWindow(run, ...dayWindow(2027, 3, 12)), true);
  assert.equal(eventSpanOverlapsWindow(run, ...dayWindow(2027, 3, 14)), false);
});

// LAF-83 / owner 2026-11-29: 11:59 PM–Late stores end_date next day but is
// one night. Collapse for membership the same way list/detail labels do.
test('after-hours Late (+1 day) stays on the start calendar day only', () => {
  const notaAlta = ev(at(2026, 11, 28, 23), at(2026, 11, 29), {
    end_time: 'Late',
    late: true,
  });
  assert.equal(eventSpanOverlapsWindow(notaAlta, ...dayWindow(2026, 11, 28)), true);
  assert.equal(eventSpanOverlapsWindow(notaAlta, ...dayWindow(2026, 11, 29)), false);
  const span = getEventCalendarSpanMs(notaAlta);
  assert.equal(new Date(span.start).getDate(), 28);
  assert.equal(new Date(span.end).getDate(), 28);
});

test('after-hours 2 AM (+1 day) still collapses (existing carve-out, gated)', () => {
  const night = ev(at(2026, 11, 28, 22), at(2026, 11, 29), {
    end_time: '2:00 AM',
  });
  assert.equal(eventSpanOverlapsWindow(night, ...dayWindow(2026, 11, 28)), true);
  assert.equal(eventSpanOverlapsWindow(night, ...dayWindow(2026, 11, 29)), false);
});

test('multi-day festival ending Late keeps every day in the short run', () => {
  const festival = ev(at(2026, 11, 27, 18), at(2026, 11, 29), {
    end_time: 'Late',
    late: true,
  });
  for (const d of [27, 28, 29]) {
    assert.equal(
      eventSpanOverlapsWindow(festival, ...dayWindow(2026, 11, d)),
      true,
      `missing on Nov ${d}`
    );
  }
});

test('late flag and Late end_time count as overnight-style ends', () => {
  assert.equal(isOvernightStyleEnd('Late', false), true);
  assert.equal(isOvernightStyleEnd('late', false), true);
  assert.equal(isOvernightStyleEnd(null, true), true);
  assert.equal(isOvernightStyleEnd('2:00 AM', false), true);
  assert.equal(isOvernightStyleEnd('4:59 AM', false), true);
  assert.equal(isOvernightStyleEnd('5:00 AM', false), false);
  assert.equal(isOvernightStyleEnd('11:00 PM', false), false);
  assert.equal(isOvernightStyleEnd(null, false), false);
});

test('effectiveEndCalendarDate collapses NOTA ALTA-style +1 day Late', () => {
  const start = new Date(2026, 10, 28);
  const end = new Date(2026, 10, 29);
  const effective = effectiveEndCalendarDate(start, end, {
    endTime: 'Late',
    late: true,
  });
  assert.ok(effective);
  assert.equal(effective.getDate(), 28);
});

test('effectiveEndCalendarDate keeps multi-day Late (delta ≥ 2)', () => {
  const start = new Date(2026, 10, 27);
  const end = new Date(2026, 10, 29);
  const effective = effectiveEndCalendarDate(start, end, {
    endTime: 'Late',
    late: true,
  });
  assert.equal(effective!.getDate(), 29);
});

test('formatEventDateSpan collapses after-hours Late to one day', () => {
  const label = formatEventDateSpan(
    '2026-11-28T00:00:00',
    '2026-11-29T00:00:00',
    { endTime: 'Late', late: true, includeStartWeekday: true }
  );
  assert.match(label, /Sat/i);
  assert.doesNotMatch(label, /–/);
  assert.doesNotMatch(label, /Sun/i);
});

test('formatEventDateSpan keeps a real next-day daytime span', () => {
  const label = formatEventDateSpan(
    '2026-11-28T10:00:00',
    '2026-11-29T18:00:00',
    { endTime: '6:00 PM', includeStartWeekday: true }
  );
  assert.match(label, /–/);
  assert.match(label, /Sat/i);
  assert.match(label, /Sun/i);
});

// LAF-88 / owner 2026-11-29: parseable clock end → leave Today one hour after;
// Late / date-only keep the 5 AM Pacific overnight floor (handled elsewhere).
test('parseClockTime reads AM/PM and rejects Late', () => {
  assert.deepEqual(parseClockTime('10:00 AM'), { hour: 10, minute: 0 });
  assert.deepEqual(parseClockTime('12:30 PM'), { hour: 12, minute: 30 });
  assert.deepEqual(parseClockTime('12:00 AM'), { hour: 0, minute: 0 });
  assert.equal(parseClockTime('Late'), null);
  assert.equal(parseClockTime('late'), null);
  assert.equal(parseClockTime(null), null);
});

test('clock end still visible before the one-hour grace', () => {
  const cars = ev(at(2026, 11, 29), at(2026, 11, 29), { end_time: '10:00 AM' });
  const at1030 = new Date(2026, 10, 29, 10, 30, 0, 0);
  assert.equal(eventStillVisibleAfterEnd(cars, at1030), true);
});

test('clock end hidden at end plus one hour', () => {
  const cars = ev(at(2026, 11, 29), at(2026, 11, 29), { end_time: '10:00 AM' });
  const at1100 = new Date(2026, 10, 29, 11, 0, 0, 0);
  assert.equal(eventStillVisibleAfterEnd(cars, at1100), false);
});

test('Late and date-only stay visible to the Today sift (5 AM floor elsewhere)', () => {
  const late = ev(at(2026, 11, 28), at(2026, 11, 29), {
    end_time: 'Late',
    late: true,
  });
  const blank = ev(at(2026, 11, 28), null);
  const at3am = new Date(2026, 10, 29, 3, 0, 0, 0);
  assert.equal(eventStillVisibleAfterEnd(late, at3am), true);
  assert.equal(eventStillVisibleAfterEnd(blank, at3am), true);
});
