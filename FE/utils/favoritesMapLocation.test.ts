import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import {
  eventMapLocationHint,
  majorityFavoritesMapLocation,
} from './favoritesMapLocation.ts';

describe('eventMapLocationHint', () => {
  it('prefers event forLocation over poster and venue city', () => {
    assert.equal(
      eventMapLocationHint({
        forLocation: 'Tokyo',
        poster: { forLocation: 'Los Angeles' },
        venue: { city: 'Culver City' },
      }),
      'Tokyo'
    );
  });

  it('falls back to poster then venue city', () => {
    assert.equal(
      eventMapLocationHint({
        poster: { forLocation: 'Los Angeles' },
        venue: { city: 'Culver City' },
      }),
      'Los Angeles'
    );
    assert.equal(
      eventMapLocationHint({ venue: { city: 'West Hollywood' } }),
      'West Hollywood'
    );
  });
});

describe('majorityFavoritesMapLocation', () => {
  it('frames LA when most favorites are LA even with one Tokyo', () => {
    const location = majorityFavoritesMapLocation([
      { forLocation: 'Los Angeles' },
      { forLocation: 'Los Angeles' },
      { forLocation: 'Los Angeles' },
      { forLocation: 'Los Angeles' },
      { forLocation: 'Los Angeles' },
      { forLocation: 'Tokyo' },
    ]);
    assert.equal(location, 'Los Angeles');
  });

  it('returns null for empty lists', () => {
    assert.equal(majorityFavoritesMapLocation([]), null);
    assert.equal(majorityFavoritesMapLocation(null), null);
  });
});
