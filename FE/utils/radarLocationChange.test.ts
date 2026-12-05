// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { CITY_CENTERS, cityCenterForLocation } from './cityRegion.ts';
import {
  radarMapSeedCenter,
  resolveRadarOrigin,
} from './radarOrigin.ts';
import { shouldRestartRadarSweep } from './radarSweep.ts';

// City switcher while Radar is open: seed + origin + sweep restart must
// follow the new page immediately (CDMX → LA and the reverse).

test('switching city pages swaps Radar seed from CDMX to LA', () => {
  const cdmxSeed = radarMapSeedCenter(cityCenterForLocation('mexicocity'));
  const laSeed = radarMapSeedCenter(cityCenterForLocation('losangeles'));
  assert.deepEqual(cdmxSeed, CITY_CENTERS.mexicocity);
  assert.deepEqual(laSeed, CITY_CENTERS.losangeles);
  assert.equal(shouldRestartRadarSweep(cdmxSeed, laSeed), true);
});

test('out-of-metro GPS on a city page does not block hopping to that GPS city', () => {
  // Viewer physically in LA looking at CDMX Radar — seed stays CDMX.
  const cdmx = CITY_CENTERS.mexicocity;
  const la = CITY_CENTERS.losangeles;
  assert.deepEqual(resolveRadarOrigin(la, cdmx), cdmx);
  // After city switcher → /losangeles, seed and origin become LA.
  assert.deepEqual(radarMapSeedCenter(la), la);
  assert.deepEqual(resolveRadarOrigin(la, la), la);
});
