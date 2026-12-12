// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { locationsFromApiPayload } from './headerLocationsApi.ts';

const locationsSrc = readFileSync(
  join(dirname(fileURLToPath(import.meta.url)), './locations.ts'),
  'utf8'
);

test('locations API payload accepts the live bare array', () => {
  assert.deepEqual(
    locationsFromApiPayload(['Bali', 'Berlin', 'Los Angeles', 'Mexico City']),
    ['Bali', 'Berlin', 'Los Angeles', 'Mexico City']
  );
});

test('locations API payload still accepts a wrapped data array', () => {
  assert.deepEqual(
    locationsFromApiPayload({ data: ['Mexico City', 'tokyo'] }),
    ['Mexico City', 'tokyo']
  );
});

test('locations API payload ignores empty or unknown shapes', () => {
  assert.deepEqual(locationsFromApiPayload(null), []);
  assert.deepEqual(locationsFromApiPayload({}), []);
  assert.deepEqual(locationsFromApiPayload({ data: 'Mexico City' }), []);
});

test('fetchAllLocations reads the live locations payload helper', () => {
  assert.match(locationsSrc, /locationsFromApiPayload/);
});
