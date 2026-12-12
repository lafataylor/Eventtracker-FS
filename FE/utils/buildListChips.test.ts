// Run: npm test
//
// List-view chip order. Desktop compact matches mobile: genres →
// offerings → age, one combined list (owner 2026-12-11). Mobile
// already prepends genres (LAF-84 / 2026-11-29).
// ticket_link never becomes a Tickets chip (LAF-181).
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  buildDesktopListChips,
  buildGenreOfferingChips,
  buildMobileListChips,
} from './buildListChips.ts';

const here = dirname(fileURLToPath(import.meta.url));
const eventCardSrc = readFileSync(
  join(here, '../components/Dashboard/EventCard.tsx'),
  'utf8'
);

test('desktop compact list chips match mobile order: genres, offerings, age', () => {
  const input = {
    offering: 'DJ Set|==|Live Band',
    genres: 'Techno, House',
    age_barrier: '18+',
  };
  assert.deepEqual(buildDesktopListChips(input), [
    'Techno',
    'House',
    'DJ Set',
    'Live Band',
    '18+',
  ]);
  assert.deepEqual(buildDesktopListChips(input), buildMobileListChips(input));
});

test('desktop compact includes genres when present', () => {
  const input = {
    offering: 'Open Bar',
    genres: 'Disco',
  };
  assert.deepEqual(buildDesktopListChips(input), ['Disco', 'Open Bar']);
  assert.deepEqual(buildDesktopListChips(input), buildMobileListChips(input));
});

test('genre+offering chips omit age (flyer / detail sparkle row)', () => {
  assert.deepEqual(
    buildGenreOfferingChips({
      offering: 'Live Music, Giveaways, Sweets, PJ Competition',
      genres: 'House, Disco',
      age_barrier: '21+',
    }),
    ['House', 'Disco', 'Live Music', 'Giveaways', 'Sweets', 'PJ Competition']
  );
});

test('mobile puts genres before offerings when genres exist', () => {
  assert.deepEqual(
    buildMobileListChips({
      offering: 'DJ Set, Open Bar',
      genres: 'Techno, House',
      age_barrier: '21+',
    }),
    ['Techno', 'House', 'DJ Set', 'Open Bar', '21+']
  );
});

test('without genres, desktop compact and mobile keep offering then age', () => {
  const input = {
    offering: 'DJ Set|==|Live Band',
    genres: null,
    age_barrier: '18+',
  };
  assert.deepEqual(buildMobileListChips(input), [
    'DJ Set',
    'Live Band',
    '18+',
  ]);
  assert.deepEqual(buildDesktopListChips(input), buildMobileListChips(input));
});

test('mobile with genres and empty offerings shows genres only', () => {
  assert.deepEqual(
    buildMobileListChips({
      offering: '',
      genres: 'Techno, House',
    }),
    ['Techno', 'House']
  );
});

test('mobile skips blank genres and still appends age', () => {
  assert.deepEqual(
    buildMobileListChips({
      offering: 'Open Bar',
      genres: '  ',
      is_age_restricted: true,
    }),
    ['Open Bar', '21+']
  );
});

test('mobile does not repeat an offering that already appears as a genre', () => {
  assert.deepEqual(
    buildMobileListChips({
      offering: 'House, Open Bar',
      genres: 'House, Techno',
    }),
    ['House', 'Techno', 'Open Bar']
  );
});

test('age is not duplicated when already in offerings', () => {
  // Offering "Tickets" is dropped (LAF-108); never re-added as a commerce chip.
  assert.deepEqual(
    buildDesktopListChips({
      offering: '18+, Tickets',
      age_barrier: '18+',
    }),
    ['18+']
  );
});

test('desktop compact skips an offering that already appears as a genre', () => {
  const input = {
    offering: 'House, Open Bar',
    genres: 'House, Techno',
  };
  assert.deepEqual(buildDesktopListChips(input), [
    'House',
    'Techno',
    'Open Bar',
  ]);
  assert.deepEqual(buildDesktopListChips(input), buildMobileListChips(input));
});

test('ticket offering tags never show as chips', () => {
  assert.deepEqual(
    buildDesktopListChips({
      offering: 'DJ Set, Tickets, ticket, Open Bar',
      genres: 'Techno',
    }),
    ['Techno', 'DJ Set', 'Open Bar']
  );
  assert.deepEqual(
    buildMobileListChips({
      offering: 'Tickets, Live Band',
      genres: 'Techno',
    }),
    ['Techno', 'Live Band']
  );
});

test('empty offering and genres yields only age when present', () => {
  assert.deepEqual(
    buildMobileListChips({
      offering: '',
      genres: '',
      age_barrier: '18+',
    }),
    ['18+']
  );
  assert.deepEqual(
    buildMobileListChips({
      offering: '',
      genres: '',
    }),
    []
  );
  assert.deepEqual(
    buildDesktopListChips({
      offering: '',
      genres: '',
      age_barrier: '18+',
    }),
    ['18+']
  );
});

test('EventCard desktop compact list packs the same combined chips as mobile, two wrap rows', () => {
  // Owner 2026-12-11: desktop compact shows genre chips with the same
  // order and +N count rule as mobile (genres+offerings+age, two rows).
  assert.match(eventCardSrc, /buildDesktopListChips/);
  assert.match(eventCardSrc, /buildMobileListChips/);
  assert.match(eventCardSrc, /maxRows:\s*MOBILE_LIST_CHIP_MAX_ROWS/);
  assert.doesNotMatch(eventCardSrc, /maxRows:\s*DESKTOP_LIST_CHIP_MAX_ROWS/);
});
