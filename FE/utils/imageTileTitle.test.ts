// Run: npm test
//
// Grid / masonry cards only (LAF-279, owner 2026-12-13): the venue sits
// on the line under the title, so a title that repeats that venue would
// show the same name twice. Strip the venue from the title on those
// tiles. List and detail keep the stored title.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { trimVenueFromImageTileTitle } from './imageTileTitle.ts';

const here = dirname(fileURLToPath(import.meta.url));
const eventCardSrc = readFileSync(
  join(here, '../components/Dashboard/EventCard.tsx'),
  'utf8'
);
const eventDetailsSrc = readFileSync(
  join(here, '../components/Dashboard/EventDetails.tsx'),
  'utf8'
);

test('strips a repeated venue name, matching case-insensitively', () => {
  assert.equal(
    trimVenueFromImageTileTitle('Techno Night at Lodge Room', 'Lodge Room'),
    'Techno Night'
  );
  assert.equal(
    trimVenueFromImageTileTitle('Techno Night at lodge room', 'Lodge Room'),
    'Techno Night'
  );
  assert.equal(
    trimVenueFromImageTileTitle('LODGE ROOM Afterparty', 'Lodge Room'),
    'Afterparty'
  );
});

test('drops leftover at / @ / similar connectors that only attached the venue', () => {
  assert.equal(
    trimVenueFromImageTileTitle('Sunday Session @ The Echo', 'The Echo'),
    'Sunday Session'
  );
  assert.equal(
    trimVenueFromImageTileTitle('Sunday Session @The Echo', 'The Echo'),
    'Sunday Session'
  );
  assert.equal(
    trimVenueFromImageTileTitle('Sunday Session at The Echo', 'The Echo'),
    'Sunday Session'
  );
  assert.equal(
    trimVenueFromImageTileTitle('Sunday Session | The Echo', 'The Echo'),
    'Sunday Session'
  );
  assert.equal(
    trimVenueFromImageTileTitle('The Echo: Sunday Session', 'The Echo'),
    'Sunday Session'
  );
  assert.equal(
    trimVenueFromImageTileTitle('Sunday Session - The Echo', 'The Echo'),
    'Sunday Session'
  );
});

test('keeps the title when it is only the venue name, so the card is not blank', () => {
  assert.equal(
    trimVenueFromImageTileTitle('Lodge Room', 'Lodge Room'),
    'Lodge Room'
  );
  assert.equal(
    trimVenueFromImageTileTitle('lodge room', 'Lodge Room'),
    'lodge room'
  );
  assert.equal(
    trimVenueFromImageTileTitle('  Lodge Room  ', 'Lodge Room'),
    '  Lodge Room  '
  );
});

test('leaves titles that do not contain the shown venue unchanged', () => {
  assert.equal(
    trimVenueFromImageTileTitle('Techno Night', 'Lodge Room'),
    'Techno Night'
  );
  assert.equal(
    trimVenueFromImageTileTitle('Techno Night', ''),
    'Techno Night'
  );
  // A shorter venue must not chew a longer word: Echo is not Echoes.
  assert.equal(
    trimVenueFromImageTileTitle('Echoes of Tomorrow', 'Echo'),
    'Echoes of Tomorrow'
  );
});

function imageTileBranch(src: string): string {
  const match = src.match(
    /\{isImageTileView && \(([\s\S]*?)\n    \)\}\n    \{isInListView/
  );
  assert.ok(match, 'image-tile branch present in EventCard');
  return match![1];
}

test('EventCard grid and masonry use the trimmed title; list keeps the stored title', () => {
  const tile = imageTileBranch(eventCardSrc);
  assert.match(eventCardSrc, /from '\.\.\/\.\.\/utils\/imageTileTitle'/);
  assert.match(eventCardSrc, /trimVenueFromImageTileTitle\(/);
  assert.match(tile, /\{imageTileTitle\}/);
  // List rows still render eventTitle, not the tile trim.
  const listBranch = eventCardSrc.slice(
    eventCardSrc.indexOf('{isInListView && !isImageTileView')
  );
  assert.match(listBranch, /\{eventTitle\}/);
  assert.doesNotMatch(listBranch, /imageTileTitle/);
  assert.doesNotMatch(listBranch, /trimVenueFromImageTileTitle/);
});

test('detail sheet does not trim the title', () => {
  assert.doesNotMatch(eventDetailsSrc, /trimVenueFromImageTileTitle/);
  assert.doesNotMatch(eventDetailsSrc, /imageTileTitle/);
});
