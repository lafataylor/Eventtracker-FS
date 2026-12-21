// Run: npm test
//
// Grid (board) and masonry cards: short month/day at the end of the card.
// Owner 2026-12-13: 12/13, 12/3, 9/13, 9/3 — no leading zeros, no year,
// no weekday. Muted (quieter than the title) so the date stays readable
// without competing with the flyer title.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { formatImageTileDate } from './imageTileDate.ts';

const here = dirname(fileURLToPath(import.meta.url));
const eventCardSrc = readFileSync(
  join(here, '../components/Dashboard/EventCard.tsx'),
  'utf8'
);
const eventDetailsSrc = readFileSync(
  join(here, '../components/Dashboard/EventDetails.tsx'),
  'utf8'
);

test('short date is month/day with no leading zeros', () => {
  assert.equal(formatImageTileDate('2026-12-13T12:00:00'), '12/13');
  assert.equal(formatImageTileDate('2026-12-03T12:00:00'), '12/3');
  assert.equal(formatImageTileDate('2026-09-13T12:00:00'), '9/13');
  assert.equal(formatImageTileDate('2026-09-03T12:00:00'), '9/3');
});

test('short date has no year, weekday, or month name', () => {
  const label = formatImageTileDate('2026-12-13T21:00:00');
  assert.equal(label, '12/13');
  assert.doesNotMatch(label, /2026/);
  assert.doesNotMatch(label, /sun|mon|tue|wed|thu|fri|sat/i);
  assert.doesNotMatch(label, /dec|jan|sep|oct/i);
});

test('missing or invalid start dates are blank', () => {
  assert.equal(formatImageTileDate(null), '');
  assert.equal(formatImageTileDate(undefined), '');
  assert.equal(formatImageTileDate(''), '');
  assert.equal(formatImageTileDate('not-a-date'), '');
});

function imageTileBranch(src: string): string {
  const match = src.match(
    /\{isImageTileView && \(([\s\S]*?)\n    \)\}\n    \{isInListView/
  );
  assert.ok(match, 'image-tile branch present in EventCard');
  return match![1];
}

test('masonry keeps the short date and does not switch to a clock', () => {
  // Owner 2026-12-20: masonry uses the grid clock format only when it
  // already shows a time. Today masonry still shows M/D.
  assert.match(
    eventCardSrc,
    /isInBoardView[\s\S]*formatGridCardDateOrTime[\s\S]*:\s*formatImageTileDate\(event\.start_date\)/
  );
  assert.doesNotMatch(
    eventCardSrc,
    /isInMasonryView\s*\?\s*formatGridCardDateOrTime/
  );
});

test('EventCard grid and masonry render the short date on the venue line', () => {
  const tile = imageTileBranch(eventCardSrc);
  assert.match(eventCardSrc, /from '\.\.\/\.\.\/utils\/imageTileDate'/);
  assert.match(eventCardSrc, /formatImageTileDate\(event\.start_date\)/);
  // Title on its own line; venue and muted date share the line under it
  // (LAF-279). Date is no longer a third line at the end of the card.
  assert.match(
    tile,
    /\{imageTileTitle\}[\s\S]*\{imageTileMeta\}[\s\S]*\{imageTileDate\}/
  );
  assert.match(tile, /flex items-baseline/);
});

test('EventCard image-tile date is muted, quieter than the title', () => {
  const tile = imageTileBranch(eventCardSrc);
  const match = tile.match(
    /\{imageTileDate \? \(\s*<p[\s\S]*?className="([^"]*)"/
  );
  assert.ok(match, 'short date <p> className present');
  const cls = match![1];
  // Title uses text-mist-white/90; muted date must be quieter, not hidden.
  assert.match(cls, /text-mist-white\/50/);
  assert.doesNotMatch(cls, /text-mist-white\/90/);
  assert.doesNotMatch(cls, /\bhidden\b/);
  assert.doesNotMatch(cls, /opacity-0/);
  assert.doesNotMatch(cls, /invisible/);
});

test('list and detail date chrome stay on the existing helpers', () => {
  assert.match(eventCardSrc, /listDateStack\(/);
  assert.match(eventCardSrc, /listDateParts\.monthDay/);
  assert.match(eventCardSrc, /formatEventDateSpan/);
  assert.doesNotMatch(eventDetailsSrc, /formatImageTileDate/);
  // Short date is only in the image-tile branch, not list rows.
  const listBranch = eventCardSrc.slice(
    eventCardSrc.indexOf('{isInListView && !isImageTileView')
  );
  assert.doesNotMatch(listBranch, /formatImageTileDate/);
});
