// Run: npm test
//
// Mobile list date column: muted weekday (text-mist-white/50 in EventCard;
// /45 is not a Tailwind opacity step and left the label black), large
// padded day, orange month.
//
// Multi-day runs (start/end on different calendar days) use an en-dash
// span in the same three-line chrome: SAT–SUN / 28–29 / NOV. Owner mock
// 2026-11-29 (LAF-80) — replaces blanking when the card sits under a
// later section day than the event's start.
//
// After-hours collapse happens in effectiveEndDateInput before this
// helper runs (LAF-83); callers pass the effective end.
import test from 'node:test';
import assert from 'node:assert/strict';
import { listDateStack } from './listDateStack.ts';
import { effectiveEndDateInput } from './eventDateSpan.ts';

test('stacked date is weekday, two-digit day, and short month', () => {
  const parts = listDateStack('2026-10-04T12:00:00');
  assert.equal(parts.weekday, 'SUN');
  assert.equal(parts.day, '04');
  assert.equal(parts.month, 'OCT');
  assert.equal(parts.monthDay, 'OCT 4');
});

test('double-digit days are not padded further', () => {
  const parts = listDateStack('2026-09-27T12:00:00');
  assert.equal(parts.weekday, 'SUN');
  assert.equal(parts.day, '27');
  assert.equal(parts.month, 'SEP');
});

test('missing or invalid dates are blank', () => {
  assert.deepEqual(listDateStack(null), {
    weekday: '',
    monthDay: '',
    day: '',
    month: '',
  });
  assert.deepEqual(listDateStack('not-a-date'), {
    weekday: '',
    monthDay: '',
    day: '',
    month: '',
  });
});

test('same calendar day with end_date stays a single-day stack', () => {
  const parts = listDateStack('2026-11-29T12:00:00', '2026-11-29T23:00:00');
  assert.equal(parts.weekday, 'SUN');
  assert.equal(parts.day, '29');
  assert.equal(parts.month, 'NOV');
  assert.equal(parts.monthDay, 'NOV 29');
});

test('cross-day span uses weekday and day ranges with en-dash', () => {
  // Mock: Holiday Zone Arts & Crafts Market — SAT–SUN / 28–29 / NOV
  const parts = listDateStack('2026-11-28T10:00:00', '2026-11-29T18:00:00');
  assert.equal(parts.weekday, 'SAT–SUN');
  assert.equal(parts.day, '28–29');
  assert.equal(parts.month, 'NOV');
  assert.equal(parts.monthDay, 'NOV 28–29');
});

test('null or invalid end_date does not force a span', () => {
  assert.equal(listDateStack('2026-11-29T12:00:00', null).weekday, 'SUN');
  assert.equal(listDateStack('2026-11-29T12:00:00', 'bogus').day, '29');
  assert.equal(listDateStack('2026-11-29T12:00:00', '').month, 'NOV');
});

test('cross-month span ranges month and monthDay', () => {
  const parts = listDateStack('2026-11-30T12:00:00', '2026-12-01T18:00:00');
  assert.equal(parts.weekday, 'MON–TUE');
  assert.equal(parts.day, '30–01');
  assert.equal(parts.month, 'NOV–DEC');
  assert.equal(parts.monthDay, 'NOV 30–DEC 1');
});

// LAF-83: EventCard passes effectiveEndDateInput so Late/+1 day is one night.
test('after-hours Late (+1 day) via effective end stays a single-day stack', () => {
  const effective = effectiveEndDateInput(
    '2026-11-28T00:00:00',
    '2026-11-29T00:00:00',
    { endTime: 'Late', late: true }
  );
  const parts = listDateStack('2026-11-28T00:00:00', effective);
  assert.equal(parts.weekday, 'SAT');
  assert.equal(parts.day, '28');
  assert.equal(parts.month, 'NOV');
  assert.equal(parts.monthDay, 'NOV 28');
});

test('next-day daytime end via effective end still spans', () => {
  const effective = effectiveEndDateInput(
    '2026-11-28T10:00:00',
    '2026-11-29T18:00:00',
    { endTime: '6:00 PM' }
  );
  const parts = listDateStack('2026-11-28T10:00:00', effective);
  assert.equal(parts.weekday, 'SAT–SUN');
  assert.equal(parts.day, '28–29');
});
