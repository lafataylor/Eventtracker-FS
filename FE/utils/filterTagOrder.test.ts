// Run: npm test
//
// 2026-12-14: the Offerings (and Genres) filter lists pin the five tags that
// appear on the most events currently loaded for the page, then a divider,
// then every other tag A–Z. Frequency is counted from those loaded events,
// not a historical city-wide total. Top-five ties break alphabetically.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  countFilterTags,
  rankFilterTags,
  rankedFilterSections,
} from './filterTagOrder.ts';

const here = dirname(fileURLToPath(import.meta.url));
const filterSrc = readFileSync(
  join(here, '../components/Filter/DashboardFilter.tsx'),
  'utf8'
);

const event = (partial: Record<string, unknown>) => partial as any;

test('countFilterTags counts each tag once per event, from comma-split values', () => {
  const counts = countFilterTags(
    [
      event({ offering: 'Open Bar, DJ, Open Bar' }),
      event({ offering: 'dj, rooftop' }),
      event({ offering: null }),
      event({ offering: '  ' }),
    ],
    'offering'
  );
  assert.equal(counts.get('open bar'), 1);
  assert.equal(counts.get('dj'), 2);
  assert.equal(counts.get('rooftop'), 1);
  assert.equal(counts.size, 3);
});

test('rankFilterTags puts the five most frequent tags first, then the rest A–Z', () => {
  const ranked = rankFilterTags(
    new Map([
      ['zeta', 1],
      ['alpha', 9],
      ['bravo', 8],
      ['charlie', 7],
      ['delta', 6],
      ['echo', 5],
      ['foxtrot', 4],
      ['golf', 3],
    ])
  );
  assert.deepEqual(ranked.top, ['alpha', 'bravo', 'charlie', 'delta', 'echo']);
  assert.deepEqual(ranked.rest, ['foxtrot', 'golf', 'zeta']);
  assert.equal(ranked.showDivider, true);
});

test('top-five ties break alphabetically, not by insertion order', () => {
  const ranked = rankFilterTags(
    new Map([
      ['mango', 3],
      ['apple', 3],
      ['pear', 3],
      ['banana', 3],
      ['kiwi', 3],
      ['orange', 3],
      ['rare', 1],
    ])
  );
  assert.deepEqual(ranked.top, [
    'apple',
    'banana',
    'kiwi',
    'mango',
    'orange',
  ]);
  assert.deepEqual(ranked.rest, ['pear', 'rare']);
});

test('top tags are omitted from the alphabetical remainder', () => {
  const ranked = rankFilterTags(
    new Map([
      ['house', 10],
      ['techno', 9],
      ['disco', 8],
      ['jazz', 7],
      ['ambient', 6],
      ['cumbia', 1],
    ])
  );
  assert.equal(ranked.top.includes('house'), true);
  assert.equal(ranked.rest.includes('house'), false);
  assert.deepEqual(ranked.rest, ['cumbia']);
});

test('fewer than five distinct tags skips the divider when nothing remains', () => {
  const ranked = rankFilterTags(
    new Map([
      ['house', 4],
      ['techno', 2],
      ['disco', 2],
    ])
  );
  assert.deepEqual(ranked.top, ['house', 'disco', 'techno']);
  assert.deepEqual(ranked.rest, []);
  assert.equal(ranked.showDivider, false);
});

test('empty counts produce empty sections and no divider', () => {
  const ranked = rankFilterTags(new Map());
  assert.deepEqual(ranked.top, []);
  assert.deepEqual(ranked.rest, []);
  assert.equal(ranked.showDivider, false);
});

test('rankedFilterSections counts from the events passed in, not a stored total', () => {
  const loaded = [
    event({ genres: 'techno, house' }),
    event({ genres: 'techno' }),
    event({ genres: 'techno, disco' }),
    event({ genres: 'jazz' }),
    event({ genres: 'house' }),
    event({ genres: 'ambient' }),
    event({ genres: 'cumbia' }),
    event({ genres: 'salsa' }),
  ];
  const ranked = rankedFilterSections(loaded, 'genres');
  assert.deepEqual(ranked.top, ['techno', 'house', 'ambient', 'cumbia', 'disco']);
  assert.deepEqual(ranked.rest, ['jazz', 'salsa']);
  assert.equal(ranked.showDivider, true);
});

test('desktop outside-click listener matches the 1380px toolbar breakpoint', () => {
  assert.match(filterSrc, /window\.innerWidth >= 1380/);
  assert.doesNotMatch(filterSrc, /window\.innerWidth >= 768/);
});

test('DashboardFilter ranks offerings and genres from its events prop', () => {
  assert.match(filterSrc, /rankedFilterSections/);
  assert.match(filterSrc, /from ['"].*filterTagOrder['"]/);
  assert.match(filterSrc, /'offering'|\"offering\"/);
  assert.match(filterSrc, /'genres'|\"genres\"/);
  assert.match(filterSrc, /showDivider/);
});

test('city pages filter events by a picked genre', () => {
  const pages = [
    '../pages/[location-name]/index.tsx',
    '../pages/index.tsx',
    '../pages/es/[location-name]/index.tsx',
    '../pages/es.tsx',
  ];
  for (const page of pages) {
    const src = readFileSync(join(here, page), 'utf8');
    assert.match(src, /filters\.genres/);
    assert.match(src, /\(event\.genres \?\? ''\)/);
  }
});
