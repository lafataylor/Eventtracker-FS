import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import {
  eventsNeedingGeocode,
  seedCoordsFromEvents,
  shouldBlockMapForGeocode,
} from './progressiveVenueGeocode.ts';

describe('seedCoordsFromEvents', () => {
  it('does not seed stored venue coords as the map pin', () => {
    const seeded = seedCoordsFromEvents([
      {
        id: 1,
        venue: { id: 10, name: 'Near', latitude: 34.1, longitude: -118.3 },
      },
      { id: 2, venue: { id: 11, name: 'Club Harlem', city: null } },
    ]);
    assert.deepEqual(seeded, {});
  });

  it('does not seed the Los Angeles city geocode pin as a venue pin', () => {
    const seeded = seedCoordsFromEvents([
      {
        id: 105273,
        venue: {
          id: 83097,
          name: 'Love Hour',
          latitude: 34.0549076,
          longitude: -118.242643,
        },
      },
      {
        id: 105097,
        venue: {
          id: 83033,
          name: 'Post Mix Film Lab / Siphonophore',
          address: '5662 Hollywood Blvd, Los Angeles, CA 90028',
          latitude: 34.0549076,
          longitude: -118.242643,
        },
      },
      {
        id: 1,
        venue: { id: 10, name: 'Near', latitude: 34.1, longitude: -118.3 },
      },
    ]);
    assert.deepEqual(seeded, {});
  });
});

describe('eventsNeedingGeocode', () => {
  it('queues venues that have an address, even if coords are already stored', () => {
    const need = eventsNeedingGeocode(
      [
        {
          id: 1,
          venue: {
            id: 10,
            name: 'Near',
            address: '1 Sunset',
            latitude: 34.1,
            longitude: -118.3,
          },
        },
        { id: 2, venue: { id: 11, name: 'Club Harlem' } },
        { id: 3, venue: { id: 12, name: null, address: null } },
      ],
      {}
    );
    assert.equal(need.length, 1);
    assert.equal(need[0].id, 1);
  });

  it('does not queue Love Hour when address is empty', () => {
    const need = eventsNeedingGeocode(
      [
        {
          id: 105273,
          venue: {
            id: 83097,
            name: 'Love Hour',
            city: 'Los Angeles',
            latitude: 34.0549076,
            longitude: -118.242643,
          },
        },
      ],
      {}
    );
    assert.deepEqual(need, []);
  });

  it('skips events already present in the existing map', () => {
    const need = eventsNeedingGeocode(
      [{ id: 2, venue: { id: 11, name: 'darling', address: '1 Sunset' } }],
      { 2: { lat: 34, lng: -118 } }
    );
    assert.deepEqual(need, []);
  });

  it('queues Hollywood by address and skips empty-address Love Hour', () => {
    const need = eventsNeedingGeocode(
      [
        {
          id: 105273,
          venue: {
            id: 83097,
            name: 'Love Hour',
            city: 'Los Angeles',
            latitude: 34.0549076,
            longitude: -118.242643,
          },
        },
        {
          id: 105097,
          venue: {
            id: 83033,
            name: 'Post Mix Film Lab / Siphonophore',
            address: '5662 Hollywood Blvd, Los Angeles, CA 90028',
            city: 'Los Angeles',
            latitude: 34.0549076,
            longitude: -118.242643,
          },
        },
        {
          id: 1,
          venue: { id: 10, name: 'Near', latitude: 34.1, longitude: -118.3 },
        },
      ],
      seedCoordsFromEvents([
        {
          id: 105273,
          venue: {
            id: 83097,
            name: 'Love Hour',
            city: 'Los Angeles',
            latitude: 34.0549076,
            longitude: -118.242643,
          },
        },
        {
          id: 105097,
          venue: {
            id: 83033,
            name: 'Post Mix Film Lab / Siphonophore',
            address: '5662 Hollywood Blvd, Los Angeles, CA 90028',
            city: 'Los Angeles',
            latitude: 34.0549076,
            longitude: -118.242643,
          },
        },
        {
          id: 1,
          venue: { id: 10, name: 'Near', latitude: 34.1, longitude: -118.3 },
        },
      ])
    );
    assert.deepEqual(
      need.map((event) => event.id),
      [105097]
    );
  });
});

describe('shouldBlockMapForGeocode', () => {
  it('never blocks first paint during progressive fill', () => {
    assert.equal(shouldBlockMapForGeocode(0, true), false);
    assert.equal(shouldBlockMapForGeocode(3, true), false);
    assert.equal(shouldBlockMapForGeocode(0, false), false);
  });
});
