// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { resolveRadarOrigin } from './radarOrigin.ts';

const city = { lat: 34.0522, lng: -118.2437 };
const user = { lat: 34.09, lng: -118.36 };

test('resolveRadarOrigin prefers user geolocation over city center', () => {
  assert.deepEqual(resolveRadarOrigin(user, city), user);
});

test('resolveRadarOrigin falls back to city center when geo missing', () => {
  assert.deepEqual(resolveRadarOrigin(null, city), city);
  assert.deepEqual(resolveRadarOrigin(undefined, city), city);
});

test('resolveRadarOrigin rejects non-finite or out-of-range coords', () => {
  assert.deepEqual(resolveRadarOrigin({ lat: NaN, lng: -118 }, city), city);
  assert.deepEqual(resolveRadarOrigin({ lat: 91, lng: -118 }, city), city);
  assert.equal(resolveRadarOrigin(null, null), null);
  assert.equal(resolveRadarOrigin({ lat: Infinity, lng: 0 }, { lat: NaN, lng: 0 }), null);
});
