// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  RADAR_FALLBACK_CENTER,
  RADAR_GEO_RELEVANT_MILES,
  radarMapSeedCenter,
  resolveRadarOrigin,
} from './radarOrigin.ts';

const city = { lat: 34.0522, lng: -118.2437 };
const user = { lat: 34.09, lng: -118.36 };
const cdmx = { lat: 19.4326, lng: -99.1332 };
const laUser = { lat: 34.0522, lng: -118.2437 };

test('resolveRadarOrigin prefers user geolocation over city center when in-region', () => {
  assert.deepEqual(resolveRadarOrigin(user, city), user);
  assert.equal(RADAR_GEO_RELEVANT_MILES, 20);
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

// 2026-12-04: owner on /mexicocity with LA GPS must stay on CDMX downtown —
// geo is only for viewers actually in that metro, not a hard yank.
test('resolveRadarOrigin keeps Mexico City when viewer GPS is Los Angeles', () => {
  assert.deepEqual(resolveRadarOrigin(laUser, cdmx), cdmx);
  assert.deepEqual(resolveRadarOrigin(laUser, cdmx, 20), cdmx);
  assert.deepEqual(resolveRadarOrigin(laUser, cdmx, 50), cdmx);
});

test('resolveRadarOrigin still uses local GPS on that city page', () => {
  const santaMonica = { lat: 34.0195, lng: -118.4912 };
  assert.deepEqual(resolveRadarOrigin(santaMonica, city), santaMonica);
  const romaNorte = { lat: 19.4194, lng: -99.1629 };
  assert.deepEqual(resolveRadarOrigin(romaNorte, cdmx), romaNorte);
});

// First Radar paint must seed the city page center, never stale/geo LA.
test('radarMapSeedCenter is always the city pin (never geo)', () => {
  assert.deepEqual(radarMapSeedCenter(cdmx), cdmx);
  assert.deepEqual(radarMapSeedCenter(city), city);
  assert.deepEqual(radarMapSeedCenter(null), RADAR_FALLBACK_CENTER);
  assert.deepEqual(radarMapSeedCenter(undefined), RADAR_FALLBACK_CENTER);
  // Seed ignores whatever GPS might arrive later — CDMX page opens on CDMX.
  assert.notDeepEqual(radarMapSeedCenter(cdmx), laUser);
});
