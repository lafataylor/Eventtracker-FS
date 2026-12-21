// Run: npm test
//
// Grid (board) cards only: today through this Sunday (America/Los_Angeles,
// week ends Sunday) show the start clock instead of the short date.
// Next Monday onward keeps M/D. No start time keeps the date.
// Owner 2026-12-20. List, masonry, and admin chrome stay unchanged.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { formatGridCardDateOrTime } from './gridWeekStartTime.ts';

const here = dirname(fileURLToPath(import.meta.url));
const eventCardSrc = readFileSync(
  join(here, '../components/Dashboard/EventCard.tsx'),
  'utf8'
);

// Sunday 2026-12-20 12:00 America/Los_Angeles = 20:00 UTC.
const sundayNoonLa = new Date('2026-12-20T20:00:00.000Z');
// Wednesday 2026-12-16 12:00 America/Los_Angeles = 20:00 UTC.
const wednesdayNoonLa = new Date('2026-12-16T20:00:00.000Z');

test('Sunday: today with a start time shows the mobile-list clock, not the date', () => {
  const label = formatGridCardDateOrTime(
    '2026-12-20T21:00:00-08:00',
    '9:00 PM',
    sundayNoonLa
  );
  assert.equal(label, '9:00p');
  assert.doesNotMatch(label, /12\/20/);
  assert.doesNotMatch(label, /am|pm/i);
});

test('Sunday: next Monday and later keep the short date', () => {
  assert.equal(
    formatGridCardDateOrTime(
      '2026-12-21T21:00:00-08:00',
      '9:00 PM',
      sundayNoonLa
    ),
    '12/21'
  );
  assert.equal(
    formatGridCardDateOrTime(
      '2026-12-25T21:00:00-08:00',
      '10:30 PM',
      sundayNoonLa
    ),
    '12/25'
  );
});

test('midweek: today through this Sunday show the clock; next Monday keeps the date', () => {
  assert.equal(
    formatGridCardDateOrTime(
      '2026-12-16T19:00:00-08:00',
      '7:00 PM',
      wednesdayNoonLa
    ),
    '7:00p'
  );
  assert.equal(
    formatGridCardDateOrTime(
      '2026-12-20T21:00:00-08:00',
      '9:30 PM',
      wednesdayNoonLa
    ),
    '9:30p'
  );
  assert.equal(
    formatGridCardDateOrTime(
      '2026-12-21T21:00:00-08:00',
      '9:00 PM',
      wednesdayNoonLa
    ),
    '12/21'
  );
});

test('this-week event with no start time keeps the date', () => {
  assert.equal(
    formatGridCardDateOrTime('2026-12-20T21:00:00-08:00', null, sundayNoonLa),
    '12/20'
  );
  assert.equal(
    formatGridCardDateOrTime('2026-12-20T21:00:00-08:00', '', sundayNoonLa),
    '12/20'
  );
  assert.equal(
    formatGridCardDateOrTime('2026-12-20T21:00:00-08:00', '...', sundayNoonLa),
    '12/20'
  );
});

test('this-week dual starts show both compact clocks', () => {
  // Owner 2026-12-20: grid shows both start times, still not an end.
  const label = formatGridCardDateOrTime(
    '2026-12-20T18:00:00-08:00',
    '6:00 PM',
    sundayNoonLa,
    '9:00 PM'
  );
  assert.equal(label, '6:00p & 9:00p');
  assert.doesNotMatch(label, /12\/20/);
  assert.doesNotMatch(label, /–|-/);
});

test('clock uses a/p and omits any end time', () => {
  const label = formatGridCardDateOrTime(
    '2026-12-20T09:30:00-08:00',
    '9:30 AM',
    sundayNoonLa
  );
  assert.equal(label, '9:30a');
  assert.doesNotMatch(label, /–|-|to/i);
});

test('week window uses America/Los_Angeles, not UTC calendar day', () => {
  // 2026-12-21 07:30 UTC is still Sunday 2026-12-20 23:30 in Los Angeles.
  const lateSundayLa = new Date('2026-12-21T07:30:00.000Z');
  assert.equal(lateSundayLa.getUTCDay(), 1, 'fixture must be Monday UTC');
  assert.equal(
    formatGridCardDateOrTime(
      '2026-12-21T05:00:00.000Z',
      '9:00 PM',
      lateSundayLa
    ),
    '9:00p'
  );
  assert.equal(
    formatGridCardDateOrTime(
      '2026-12-21T21:00:00-08:00',
      '9:00 PM',
      lateSundayLa
    ),
    '12/21'
  );
});

test('EventCard uses the this-week clock on grid only', () => {
  assert.match(eventCardSrc, /from '\.\.\/\.\.\/utils\/gridWeekStartTime'/);
  assert.match(eventCardSrc, /formatGridCardDateOrTime\(/);
  assert.match(
    eventCardSrc,
    /formatGridCardDateOrTime\(\s*event\.start_date,\s*event\.start_time,\s*undefined,\s*event\.second_start_time/
  );
  // Board (grid) is the only tile mode that swaps in the clock.
  assert.match(
    eventCardSrc,
    /isInBoardView\s*\?\s*formatGridCardDateOrTime/
  );
  assert.match(eventCardSrc, /formatImageTileDate\(event\.start_date\)/);
  const tileStart = eventCardSrc.indexOf('{isImageTileView && (');
  const listStart = eventCardSrc.indexOf('{isInListView && !isImageTileView');
  assert.ok(tileStart >= 0 && listStart > tileStart);
  const tile = eventCardSrc.slice(tileStart, listStart);
  assert.match(tile, /\{imageTileDate\}/);
  // List rows keep the stacked date and their own time chrome.
  const listBranch = eventCardSrc.slice(listStart);
  assert.doesNotMatch(listBranch, /formatGridCardDateOrTime/);
  assert.match(eventCardSrc, /listDateStack\(/);
  assert.match(listBranch, /listDateParts/);
  assert.match(listBranch, /mobileListStartTime/);
});
