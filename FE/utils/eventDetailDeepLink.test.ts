// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  cityEventDeepLinkPath,
  eventIdFromQuery,
  queryWithoutEvent,
} from './eventDetailDeepLink.ts';

const here = dirname(fileURLToPath(import.meta.url));
const shareSrc = readFileSync(
  join(here, '../pages/event/share/[id].tsx'),
  'utf8'
);
const documentSrc = readFileSync(
  join(here, '../pages/_document.tsx'),
  'utf8'
);
const appSrc = readFileSync(join(here, '../pages/_app.tsx'), 'utf8');
const manifestApiSrc = readFileSync(
  join(here, '../pages/api/manifest.ts'),
  'utf8'
);
const locationDropdownSrc = readFileSync(
  join(here, '../components/Dashboard/LocationDropdown.tsx'),
  'utf8'
);
const eventDetailsSrc = readFileSync(
  join(here, '../components/Dashboard/EventDetails.tsx'),
  'utf8'
);

test('eventIdFromQuery reads string or first array value', () => {
  assert.equal(eventIdFromQuery({ event: '42' }), '42');
  assert.equal(eventIdFromQuery({ event: ['99', '1'] }), '99');
  assert.equal(eventIdFromQuery({ event: ' 7 ' }), '7');
  assert.equal(eventIdFromQuery({}), null);
  assert.equal(eventIdFromQuery({ event: '' }), null);
  assert.equal(eventIdFromQuery({ event: [] }), null);
});

test('queryWithoutEvent drops only the event key', () => {
  assert.deepEqual(
    queryWithoutEvent({
      'location-name': 'tokyo',
      event: '12',
    }),
    { 'location-name': 'tokyo' }
  );
});

test('cityEventDeepLinkPath keeps a trailing slash before the query', () => {
  assert.equal(cityEventDeepLinkPath('/tokyo', 15), '/tokyo/?event=15');
  assert.equal(cityEventDeepLinkPath('/tokyo/', 15), '/tokyo/?event=15');
  assert.equal(
    cityEventDeepLinkPath('/es/losangeles', '99'),
    '/es/losangeles/?event=99'
  );
});

test('share page redirects into city ?event= deep link, does not nest Home', () => {
  assert.match(shareSrc, /cityEventDeepLinkPath/);
  assert.match(shareSrc, /sharedEventCityPath/);
  assert.match(shareSrc, /router\.replace/);
  assert.doesNotMatch(shareSrc, /import Home/);
  assert.doesNotMatch(shareSrc, /<Home\s*\/>/);
});

test('web manifest scopes the whole site; start_url is city/admin-aware (LAF-183/184/209)', () => {
  // Dynamic /api/manifest keeps scope "/" (city hops stay in-app) while
  // start_url follows the page via _app → pwaManifestHref (LAF-184/209).
  assert.match(manifestApiSrc, /buildWebManifest/);
  assert.match(manifestApiSrc, /scope/);
  assert.match(manifestApiSrc, /LAF-209/);
  assert.match(appSrc, /pwaManifestHref/);
  assert.match(appSrc, /rel="manifest"/);
  assert.match(documentSrc, /apple-mobile-web-app-capable/);
  assert.doesNotMatch(documentSrc, /manifest\.webmanifest/);
});

test('city dropdown remembers lastCity before navigating', () => {
  assert.match(locationDropdownSrc, /rememberLastCity/);
});

test('EventDetails close clears ?event= and uses sharedEventClosePath on share', () => {
  assert.match(eventDetailsSrc, /queryWithoutEvent/);
  assert.match(eventDetailsSrc, /sharedEventClosePath/);
  assert.match(eventDetailsSrc, /readLastCity/);
  assert.doesNotMatch(eventDetailsSrc, /sharedEventCityPath\(/);
});
