// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  coordsFromGeocodePayload,
  isGeocodeableAddress,
  isPlaceholderCaliforniaCenter,
  PLACEHOLDER_CALIFORNIA_CENTER,
} from './geocodeConstants.ts';

test('placeholder California center is the Fresno-area pin from the bug', () => {
  assert.equal(PLACEHOLDER_CALIFORNIA_CENTER.lat, 36.7783);
  assert.equal(PLACEHOLDER_CALIFORNIA_CENTER.lng, -119.4179);
  assert.equal(isPlaceholderCaliforniaCenter(PLACEHOLDER_CALIFORNIA_CENTER), true);
  assert.equal(isPlaceholderCaliforniaCenter({ lat: 34.05, lng: -118.24 }), false);
  assert.equal(isPlaceholderCaliforniaCenter(null), false);
});

test('empty / N/A addresses are not geocodeable (must not invent Fresno coords)', () => {
  assert.equal(isGeocodeableAddress(''), false);
  assert.equal(isGeocodeableAddress('N/A'), false);
  assert.equal(isGeocodeableAddress('...'), false);
  assert.equal(isGeocodeableAddress(', , ,'), false);
  assert.equal(isGeocodeableAddress('2035 Bay St, Los Angeles'), true);
});

test('coordsFromGeocodePayload reads top-level or nested data', () => {
  assert.deepEqual(coordsFromGeocodePayload({ latitude: 34.01, longitude: -118.45 }), {
    lat: 34.01,
    lng: -118.45,
  });
  assert.deepEqual(
    coordsFromGeocodePayload({ data: { latitude: 34.01, longitude: -118.45 } }),
    { lat: 34.01, lng: -118.45 }
  );
  assert.equal(coordsFromGeocodePayload({ status: 'failure' }), null);
  assert.equal(coordsFromGeocodePayload(null), null);
});
