import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { SUGGEST_CITY_PLACES_TIMEOUT_MS } from './citySuggest.ts';

describe('suggestAdminCityPlaces timeout', () => {
  it('uses a longer timeout than the default axios 30s (LAF-151)', () => {
    assert.equal(SUGGEST_CITY_PLACES_TIMEOUT_MS, 120000);
    assert.ok(SUGGEST_CITY_PLACES_TIMEOUT_MS > 30000);
  });
});
