// Run: npm test
//
// Mobile list start under the date stack: compact "10:00p" / "9:30a"
// (single-letter meridian). End time stays off this chrome. LAF-189.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { formatMobileListStartTime } from './listStartTime.ts';

test('formats afternoon start with trailing p', () => {
  assert.equal(formatMobileListStartTime('10:00 PM'), '10:00p');
  assert.equal(formatMobileListStartTime('10:00 pm'), '10:00p');
});

test('formats morning start with trailing a', () => {
  assert.equal(formatMobileListStartTime('9:30 AM'), '9:30a');
  assert.equal(formatMobileListStartTime('09:05 am'), '9:05a');
});

test('blank / unparseable / ellipsis yield empty', () => {
  assert.equal(formatMobileListStartTime(null), '');
  assert.equal(formatMobileListStartTime(undefined), '');
  assert.equal(formatMobileListStartTime(''), '');
  assert.equal(formatMobileListStartTime('...'), '');
  assert.equal(formatMobileListStartTime('doors open'), '');
});

test('never emits am/pm spelling', () => {
  const samples = ['10:00 PM', '11:45 am', '1:00 PM', '12:00 AM'];
  for (const sample of samples) {
    const out = formatMobileListStartTime(sample);
    assert.doesNotMatch(out, /am|pm/i);
    assert.match(out, /[ap]$/);
  }
});

test('two showtimes show both compact starts', () => {
  // Owner 2026-12-20: one listing, both starts. 105301 is 6pm & 9pm.
  assert.equal(
    formatMobileListStartTime('6:00 PM', '9:00 PM'),
    '6:00p & 9:00p'
  );
  assert.equal(formatMobileListStartTime('6:00 PM', null), '6:00p');
  assert.equal(formatMobileListStartTime('6:00 PM', '6:00 PM'), '6:00p');
});

test('EventCard wires helper under mobile date stack only', () => {
  const here = dirname(fileURLToPath(import.meta.url));
  const cardPath = join(here, '..', 'components', 'Dashboard', 'EventCard.tsx');
  const source = readFileSync(cardPath, 'utf8');
  assert.match(source, /from '\.\.\/\.\.\/utils\/listStartTime'/);
  assert.match(source, /formatMobileListStartTime\(/);
  // Mobile date column shows the compact start; desktop list keeps
  // formattedTime (full AM/PM). End time must not appear in that column.
  const mobileListStart = source.indexOf('md:hidden w-full flex items-stretch');
  const mobileListEnd = source.indexOf('{!isImageTileView && !isInListView && (');
  assert.ok(mobileListStart >= 0 && mobileListEnd > mobileListStart);
  const mobileDateCol = source.slice(mobileListStart, mobileListEnd);
  assert.match(mobileDateCol, /mobileListStartTime/);
  assert.doesNotMatch(mobileDateCol, /event\.end_time/);
  assert.match(
    source,
    /const mobileListStartTime = formatMobileListStartTime\(\s*event\.start_time,\s*event\.second_start_time\s*\)/
  );
  // Desktop list clocks also show both starts (owner 2026-12-20).
  assert.match(source, /formatListStartTimes\(/);
  assert.match(source, /event\.second_start_time/);
  // Two compact starts need a wider date column than w-10, or the
  // second meridian clips on a phone (2026-12-20).
  assert.match(source, /event\.second_start_time \? 'w-\[4\.75rem\] '/);
  assert.match(source, /8\.75rem/);
});
