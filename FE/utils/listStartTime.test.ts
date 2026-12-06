// Run: npm test
//
// Mobile list start under the date stack: compact "10p" / "9:30a"
// (single-letter meridian, omit :00). End time stays off this chrome.
// LAF-189 / LAF-196.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { formatMobileListStartTime } from './listStartTime.ts';

test('omits :00 minutes with trailing p', () => {
  assert.equal(formatMobileListStartTime('10:00 PM'), '10p');
  assert.equal(formatMobileListStartTime('10:00 pm'), '10p');
  assert.equal(formatMobileListStartTime('9:00 PM'), '9p');
  assert.equal(formatMobileListStartTime('8:00 AM'), '8a');
});

test('keeps non-zero minutes', () => {
  assert.equal(formatMobileListStartTime('9:30 AM'), '9:30a');
  assert.equal(formatMobileListStartTime('7:30 PM'), '7:30p');
  assert.equal(formatMobileListStartTime('10:45 PM'), '10:45p');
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
  const samples = ['10:00 PM', '11:45 am', '1:00 PM', '12:00 AM', '7:30 PM'];
  for (const sample of samples) {
    const out = formatMobileListStartTime(sample);
    assert.doesNotMatch(out, /am|pm/i);
    assert.match(out, /[ap]$/);
  }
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
    /const mobileListStartTime = formatMobileListStartTime\(event\.start_time\)/
  );
});
