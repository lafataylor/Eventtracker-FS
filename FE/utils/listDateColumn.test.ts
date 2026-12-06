// Run: npm test
//
// Mobile list date column classes (LAF-196): weekday + month share size and
// tracking; start time matches weekday typeface; spacing before time and
// above the heart. EventCard must wire these helpers.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  mobileListDateDayClass,
  mobileListDateHeartWrapClass,
  mobileListDateIsSpan,
  mobileListDateLabelSizeClass,
  mobileListDateMonthClass,
  mobileListDateStartTimeClass,
  mobileListDateWeekdayClass,
} from './listDateColumn.ts';

test('weekday and month share single-day size and tracking', () => {
  const shared = mobileListDateLabelSizeClass(false);
  assert.match(shared, /text-\[10px\]/);
  assert.match(shared, /tracking-\[0\.14em\]/);
  assert.equal(
    mobileListDateLabelSizeClass(false),
    mobileListDateLabelSizeClass(false)
  );
  assert.match(mobileListDateWeekdayClass(false), /tracking-\[0\.14em\]/);
  assert.match(mobileListDateMonthClass(false), /tracking-\[0\.14em\]/);
  assert.match(mobileListDateWeekdayClass(false), /text-\[10px\]/);
  assert.match(mobileListDateMonthClass(false), /text-\[10px\]/);
  // Month used to be 0.12em — must not diverge from weekday.
  assert.doesNotMatch(mobileListDateMonthClass(false), /0\.12em/);
});

test('span labels shrink to one line in w-10', () => {
  const span = mobileListDateLabelSizeClass(true);
  assert.match(span, /text-\[8px\]/);
  assert.match(span, /tracking-normal/);
  assert.match(mobileListDateWeekdayClass(true), /text-\[8px\]/);
  assert.match(mobileListDateMonthClass(true), /text-\[8px\]/);
});

test('start time matches weekday typeface treatment', () => {
  const time = mobileListDateStartTimeClass();
  const weekday = mobileListDateWeekdayClass(false);
  assert.match(time, /text-\[10px\]/);
  assert.match(time, /tracking-\[0\.14em\]/);
  assert.match(time, /text-mist-white\/50/);
  assert.match(time, /leading-none/);
  assert.match(weekday, /text-\[10px\]/);
  assert.match(weekday, /tracking-\[0\.14em\]/);
  assert.match(weekday, /text-mist-white\/50/);
  // Slightly more space before time than the tight day/month 3px gaps.
  assert.match(time, /\bmt-1\.5\b/);
  assert.doesNotMatch(time, /mt-\[3px\]/);
});

test('day stays large bold; month stays orange semibold', () => {
  assert.match(mobileListDateDayClass(false), /text-\[22px\]/);
  assert.match(mobileListDateDayClass(false), /font-semibold/);
  assert.match(mobileListDateDayClass(true), /text-\[12px\]/);
  assert.match(mobileListDateMonthClass(false), /text-beaming-orange/);
  assert.match(mobileListDateMonthClass(false), /font-semibold/);
  assert.match(mobileListDateDayClass(false), /mt-\[3px\]/);
  assert.match(mobileListDateMonthClass(false), /mt-\[3px\]/);
});

test('heart wrap keeps a comfortable gap above the outline', () => {
  const heart = mobileListDateHeartWrapClass();
  assert.match(heart, /\bmt-2\b/);
  assert.match(heart, /h-6/);
  assert.match(heart, /w-6/);
});

test('isSpan detects en-dash multi-day labels only', () => {
  assert.equal(mobileListDateIsSpan('SAT'), false);
  assert.equal(mobileListDateIsSpan('DEC'), false);
  assert.equal(mobileListDateIsSpan('SAT–SUN'), true);
  assert.equal(mobileListDateIsSpan('NOV–DEC'), true);
  assert.equal(mobileListDateIsSpan(''), false);
  assert.equal(mobileListDateIsSpan(null), false);
});

test('EventCard wires date-column helpers on mobile list only', () => {
  const here = dirname(fileURLToPath(import.meta.url));
  const cardPath = join(here, '..', 'components', 'Dashboard', 'EventCard.tsx');
  const source = readFileSync(cardPath, 'utf8');
  assert.match(source, /from '\.\.\/\.\.\/utils\/listDateColumn'/);
  assert.match(source, /mobileListDateWeekdayClass\(/);
  assert.match(source, /mobileListDateMonthClass\(/);
  assert.match(source, /mobileListDateStartTimeClass\(/);
  assert.match(source, /mobileListDateHeartWrapClass\(/);

  const mobileListStart = source.indexOf('md:hidden w-full flex items-stretch');
  const mobileListEnd = source.indexOf('{!isImageTileView && !isInListView && (');
  assert.ok(mobileListStart >= 0 && mobileListEnd > mobileListStart);
  const mobileDateCol = source.slice(mobileListStart, mobileListEnd);
  assert.match(mobileDateCol, /mobileListDateWeekdayClass/);
  assert.match(mobileDateCol, /mobileListDateMonthClass/);
  assert.match(mobileDateCol, /mobileListDateStartTimeClass/);
  assert.match(mobileDateCol, /mobileListDateHeartWrapClass/);
  // Desktop list column must not pick up the mobile helpers.
  const desktopDate = source.slice(
    source.indexOf('text-left leading-tight pointer-events-none'),
    mobileListStart
  );
  assert.doesNotMatch(desktopDate, /mobileListDateWeekdayClass/);
});
