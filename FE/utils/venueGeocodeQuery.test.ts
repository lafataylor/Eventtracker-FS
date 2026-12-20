import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import {
  mapLocationFooterMessage,
  primaryVenueGeocodeQuery,
  venueForGeocode,
  venueGeocodeQueries,
  venueHasMapLinkDestination,
  venueMapLinkQuery,
  venuePinGeocodeQueries,
} from './venueGeocodeQuery.ts';

describe('venueGeocodeQueries', () => {
  it('prefers full street line when address exists', () => {
    assert.deepEqual(
      venueGeocodeQueries({
        name: 'Club Tee Gee',
        address: '3210 Glendale Blvd',
        city: 'Los Angeles',
        state: 'CA',
        country: 'USA',
      }),
      [
        '3210 Glendale Blvd, Los Angeles, CA, USA',
        '3210 Glendale Blvd',
        'Club Tee Gee, Los Angeles, CA, USA',
        'Los Angeles, CA, USA',
      ]
    );
  });

  it('uses venue name + region when address is null (Favorites card case)', () => {
    assert.deepEqual(
      venueGeocodeQueries({
        name: 'Blue Note',
        address: null,
        city: 'Tokyo',
        state: null,
        country: 'Japan',
      }),
      ['Blue Note, Tokyo, Japan', 'Tokyo, Japan']
    );
  });

  it('falls back to bare venue name when that is all we have', () => {
    assert.deepEqual(
      venueGeocodeQueries({
        name: 'darling',
        address: null,
        city: null,
        state: null,
        country: null,
      }),
      ['darling']
    );
  });

  it('returns empty for missing / blank venues', () => {
    assert.deepEqual(venueGeocodeQueries(null), []);
    assert.deepEqual(venueGeocodeQueries({}), []);
    assert.deepEqual(
      venueGeocodeQueries({ name: 'N/A', address: '...', city: '' }),
      []
    );
  });
});

describe('venuePinGeocodeQueries', () => {
  it('looks up the street first for Post Mix Film Lab', () => {
    assert.deepEqual(
      venuePinGeocodeQueries({
        name: 'Post Mix Film Lab / Siphonophore',
        address: '5662 Hollywood Blvd, Los Angeles, CA 90028',
        city: 'Los Angeles',
        state: 'CA',
        country: 'USA',
      }),
      [
        '5662 Hollywood Blvd, Los Angeles, CA 90028, Los Angeles, CA, USA',
        '5662 Hollywood Blvd, Los Angeles, CA 90028',
        'Post Mix Film Lab / Siphonophore, Los Angeles, CA, USA',
      ]
    );
  });

  it('looks up Love Hour by name plus city, not city-only', () => {
    assert.deepEqual(
      venuePinGeocodeQueries({
        name: 'Love Hour',
        address: null,
        city: 'Los Angeles',
        state: 'CA',
        country: 'USA',
      }),
      ['Love Hour, Los Angeles, CA, USA']
    );
  });
});

describe('primaryVenueGeocodeQuery', () => {
  it('returns the richest candidate', () => {
    assert.equal(
      primaryVenueGeocodeQuery({
        name: 'Money Cat',
        city: 'Los Angeles',
        state: 'CA',
      }),
      'Money Cat, Los Angeles, CA'
    );
  });
});

describe('venueForGeocode', () => {
  it('borrows forLocation when venue.city is empty', () => {
    assert.deepEqual(
      venueGeocodeQueries(
        venueForGeocode(
          { name: 'Blue Note', city: null },
          ['Tokyo', 'Los Angeles']
        )
      ),
      ['Blue Note, Tokyo', 'Tokyo']
    );
  });

  it('keeps an existing venue city', () => {
    assert.equal(
      venueForGeocode({ name: 'darling', city: 'Los Angeles' }, ['Tokyo'])
        ?.city,
      'Los Angeles'
    );
  });
});

describe('venueHasMapLinkDestination / venueMapLinkQuery', () => {
  it('does not link bare name with no metro hint or coords', () => {
    const clubHarlem = {
      name: 'Club Harlem',
      address: null,
      city: null,
      state: null,
      country: null,
    };
    assert.equal(venueHasMapLinkDestination(clubHarlem), false);
    assert.equal(venueMapLinkQuery(clubHarlem), null);
  });

  it('links name + forLocation metro so on-demand geocode can run', () => {
    const clubHarlem = {
      name: 'Club Harlem',
      address: null,
      city: null,
      state: null,
      country: null,
    };
    assert.equal(
      venueHasMapLinkDestination(clubHarlem, ['Los Angeles']),
      true
    );
    assert.equal(
      venueMapLinkQuery(clubHarlem, ['Los Angeles']),
      'Club Harlem, Los Angeles'
    );
  });

  it('links when street address exists', () => {
    const venue = {
      name: 'Club Tee Gee',
      address: '3210 Glendale Blvd',
      city: 'Los Angeles',
      state: 'CA',
      country: 'USA',
    };
    assert.equal(venueHasMapLinkDestination(venue), true);
    assert.equal(
      venueMapLinkQuery(venue),
      '3210 Glendale Blvd, Los Angeles, CA, USA'
    );
  });

  it('links name+region without street (real destination via city)', () => {
    const venue = {
      name: 'Blue Note',
      address: null,
      city: 'Tokyo',
      country: 'Japan',
    };
    assert.equal(venueHasMapLinkDestination(venue), true);
    assert.equal(venueMapLinkQuery(venue), 'Blue Note, Tokyo, Japan');
  });

  it('links coords-only venues via lat,lng (not bare name)', () => {
    const venue = {
      name: 'Club Harlem',
      address: null,
      city: null,
      latitude: 35.75,
      longitude: 139.7,
    };
    assert.equal(venueHasMapLinkDestination(venue), true);
    assert.equal(venueMapLinkQuery(venue), '35.75,139.7');
  });
});

describe('mapLocationFooterMessage', () => {
  it('warns only when some events lack pins', () => {
    assert.equal(
      mapLocationFooterMessage({
        eventCount: 6,
        pinCount: 2,
        isGeocoding: false,
      }),
      'Some events may not have location data.'
    );
  });

  it('does not warn when every event has a pin', () => {
    assert.equal(
      mapLocationFooterMessage({
        eventCount: 6,
        pinCount: 6,
        isGeocoding: false,
      }),
      '6 locations on the map.'
    );
  });

  it('reports empty after geocoding finishes with no pins', () => {
    assert.equal(
      mapLocationFooterMessage({
        eventCount: 3,
        pinCount: 0,
        isGeocoding: false,
      }),
      'No events have location data. Check console for geocoding details.'
    );
  });
});
