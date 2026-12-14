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

test('drops leftover Spanish en that only attached the shown venue', () => {
  // Live CDMX tiles 2026-12-14: venue was stripped, leftover "en"/"EN"
  // stayed on the card while the venue sat on the line below.
  assert.equal(
    trimVenueFromImageTileTitle('Las Potrancas en Baldío', 'Baldío'),
    'Las Potrancas'
  );
  assert.equal(
    trimVenueFromImageTileTitle("NEW YEAR'S EVE EN CANA", 'CANA'),
    "NEW YEAR'S EVE"
  );
  assert.equal(
    trimVenueFromImageTileTitle('Nixta en Baldío', 'Baldío'),
    'Nixta'
  );
  assert.equal(
    trimVenueFromImageTileTitle('2manydjs DJ Set en Mesones 72', 'Mesones 72'),
    '2manydjs DJ Set'
  );
  assert.equal(
    trimVenueFromImageTileTitle(
      'Cuadros de una exposición - Año Nuevo 2027 en Filigrana',
      'Filigrana'
    ),
    'Cuadros de una exposición - Año Nuevo 2027'
  );
  assert.equal(
    trimVenueFromImageTileTitle('Festín de Año Nuevo en Lina', 'Lina'),
    'Festín de Año Nuevo'
  );
});

test('keeps en when it is part of the event name, not a leftover venue connector', () => {
  // "en México" names the country, which is not the venue shown below.
  assert.equal(
    trimVenueFromImageTileTitle('Navidades en México', 'Castillo de Chapultepec'),
    'Navidades en México'
  );
  // After the venue gap is gone, an earlier "en" that belongs to the
  // name stays: only the attaching "en" next to Baldío is dropped.
  assert.equal(
    trimVenueFromImageTileTitle('Concierto en Vivo en Baldío', 'Baldío'),
    'Concierto en Vivo'
  );
  // A word that merely ends in "en" is not a leftover connector.
  assert.equal(
    trimVenueFromImageTileTitle('Open Baldío', 'Baldío'),
    'Open'
  );
  assert.equal(
    trimVenueFromImageTileTitle('Bien Baldío', 'Baldío'),
    'Bien'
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
