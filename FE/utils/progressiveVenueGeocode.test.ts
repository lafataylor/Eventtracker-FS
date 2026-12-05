import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import {
  eventsNeedingGeocode,
  seedCoordsFromEvents,
  shouldBlockMapForGeocode,
} from './progressiveVenueGeocode.ts';

describe('seedCoordsFromEvents', () => {
  it('seeds only events that already have venue coords', () => {
    const seeded = seedCoordsFromEvents([
      {
        id: 1,
        venue: { id: 10, name: 'Near', latitude: 34.1, longitude: -118.3 },
      },
      { id: 2, venue: { id: 11, name: 'Club Harlem', city: null } },
    ]);
    assert.deepEqual(seeded, { 1: { lat: 34.1, lng: -118.3 } });
  });
});

describe('eventsNeedingGeocode', () => {
  it('queues name-only venues that lack a pin', () => {
    const need = eventsNeedingGeocode(
      [
        {
          id: 1,
          venue: { id: 10, name: 'Near', latitude: 34.1, longitude: -118.3 },
        },
        { id: 2, venue: { id: 11, name: 'Club Harlem' } },
        { id: 3, venue: { id: 12, name: null, address: null } },
      ],
      { 1: { lat: 34.1, lng: -118.3 } }
    );
    assert.equal(need.length, 1);
    assert.equal(need[0].id, 2);
  });

  it('skips events already present in the existing map', () => {
    const need = eventsNeedingGeocode(
      [{ id: 2, venue: { id: 11, name: 'darling' } }],
      { 2: { lat: 34, lng: -118 } }
    );
    assert.deepEqual(need, []);
  });
});

describe('shouldBlockMapForGeocode', () => {
  it('never blocks first paint during progressive fill', () => {
    assert.equal(shouldBlockMapForGeocode(0, true), false);
    assert.equal(shouldBlockMapForGeocode(3, true), false);
    assert.equal(shouldBlockMapForGeocode(0, false), false);
  });
});
