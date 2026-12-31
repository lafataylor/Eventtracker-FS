// Run: npm test
//
// 2026-12-31: city share cards used "comprehensive list of events" copy that
// the owner replaced. Every English and Spanish city page must serve the
// approved sentence on the description, og:description, and twitter:description
// tags. Share images stay the existing preview files.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const englishCitySrc = readFileSync(
  join(here, '../pages/[location-name]/index.tsx'),
  'utf8'
);
const spanishCitySrc = readFileSync(
  join(here, '../pages/es/[location-name]/index.tsx'),
  'utf8'
);

const ENGLISH =
  'A curated list of events in a few of my favorite cities around the world.';
const SPANISH =
  'Una lista curada de eventos en algunas de mis ciudades favoritas del mundo.';
const OLD_ENGLISH = 'comprehensive list of events';
const OLD_SPANISH = 'lista completa de eventos';

function countOccurrences(src: string, needle: string) {
  return src.split(needle).length - 1;
}

test('English city pages serve the approved share description on every public tag', () => {
  assert.equal(countOccurrences(englishCitySrc, ENGLISH), 3);
  assert.match(
    englishCitySrc,
    /name="description"[\s\S]*?A curated list of events in a few of my favorite cities around the world\./
  );
  assert.match(
    englishCitySrc,
    /property="og:description" content="A curated list of events in a few of my favorite cities around the world\."/
  );
  assert.match(
    englishCitySrc,
    /name="twitter:description" content="A curated list of events in a few of my favorite cities around the world\."/
  );
  assert.doesNotMatch(englishCitySrc, new RegExp(OLD_ENGLISH));
});

test('Spanish city pages serve the matching Spanish share description on every public tag', () => {
  assert.equal(countOccurrences(spanishCitySrc, SPANISH), 3);
  assert.match(
    spanishCitySrc,
    /name="description"[\s\S]*?Una lista curada de eventos en algunas de mis ciudades favoritas del mundo\./
  );
  assert.match(
    spanishCitySrc,
    /property="og:description" content="Una lista curada de eventos en algunas de mis ciudades favoritas del mundo\."/
  );
  assert.match(
    spanishCitySrc,
    /name="twitter:description" content="Una lista curada de eventos en algunas de mis ciudades favoritas del mundo\."/
  );
  assert.doesNotMatch(spanishCitySrc, new RegExp(OLD_SPANISH));
});

test('city share images stay the existing preview files', () => {
  for (const src of [englishCitySrc, spanishCitySrc]) {
    assert.match(src, /\/social_share_preview\.jpg/);
    assert.match(src, /\/sf_social_share_preview\.jpg/);
  }
});
