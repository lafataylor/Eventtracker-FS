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

const hollywood = {
  name: 'Post Mix Film Lab / Siphonophore',
  address: '5662 Hollywood Blvd, Los Angeles, CA 90028',
  city: 'Los Angeles',
  state: 'CA',
  country: 'USA',
};

const loveHour = {
  name: 'Love Hour',
  address: null,
  city: 'Los Angeles',
  state: 'CA',
  country: 'USA',
  latitude: 34.0549076,
  longitude: -118.242643,
};

describe('venueGeocodeQueries', () => {
  it('uses the venue address field only', () => {
    assert.deepEqual(
      venueGeocodeQueries({
        name: 'Club Tee Gee',
        address: '3210 Glendale Blvd',
        city: 'Los Angeles',
        state: 'CA',
        country: 'USA',
      }),
      ['3210 Glendale Blvd']
    );
  });

  it('does not fall back to venue name plus city when address is null', () => {
    assert.deepEqual(venueGeocodeQueries(loveHour), []);
  });

  it('does not fall back to a bare venue name', () => {
    assert.deepEqual(
      venueGeocodeQueries({
        name: 'darling',
        address: null,
        city: null,
        state: null,
        country: null,
      }),
      []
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
  it('geocodes the Hollywood street for Post Mix Film Lab', () => {
    assert.deepEqual(venuePinGeocodeQueries(hollywood), [
      '5662 Hollywood Blvd, Los Angeles, CA 90028',
    ]);
  });

  it('returns no query for Love Hour when address is empty', () => {
    assert.deepEqual(venuePinGeocodeQueries(loveHour), []);
  });
});

describe('primaryVenueGeocodeQuery', () => {
  it('returns the address field', () => {
    assert.equal(
      primaryVenueGeocodeQuery({
        name: 'Money Cat',
        address: '100 Main St',
        city: 'Los Angeles',
        state: 'CA',
      }),
      '100 Main St'
    );
  });

  it('returns null when address is empty', () => {
    assert.equal(
      primaryVenueGeocodeQuery({
        name: 'Money Cat',
        city: 'Los Angeles',
        state: 'CA',
      }),
      null
    );
  });
});

describe('venueForGeocode', () => {
  it('still borrows forLocation when venue.city is empty', () => {
    assert.equal(
      venueForGeocode({ name: 'Blue Note', city: null }, [
        'Tokyo',
        'Los Angeles',
      ])?.city,
      'Tokyo'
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
  it('does not link bare name with no address', () => {
    const clubHarlem = {
      name: 'Club Harlem',
      address: null,
      city: null,
      state: null,
      country: null,
    };
    assert.equal(venueHasMapLinkDestination(clubHarlem), false);
    assert.equal(venueMapLinkQuery(clubHarlem), null);
    assert.equal(
      venueHasMapLinkDestination(clubHarlem, ['Los Angeles']),
      false
    );
    assert.equal(venueMapLinkQuery(clubHarlem, ['Los Angeles']), null);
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
    assert.equal(venueMapLinkQuery(venue), '3210 Glendale Blvd');
  });

  it('geocodes the Hollywood address for event 105097', () => {
    assert.equal(venueHasMapLinkDestination(hollywood), true);
    assert.equal(
      venueMapLinkQuery(hollywood),
      '5662 Hollywood Blvd, Los Angeles, CA 90028'
    );
  });

  it('leaves a Hollywood address alone when the list city is already in it', () => {
    assert.equal(
      venueMapLinkQuery(hollywood, ['Los Angeles']),
      '5662 Hollywood Blvd, Los Angeles, CA 90028'
    );
    assert.deepEqual(venuePinGeocodeQueries(hollywood, ['losangeles']), [
      '5662 Hollywood Blvd, Los Angeles, CA 90028',
    ]);
  });

  it('appends the list city for event 105301 when the street has no city', () => {
    const slowJamz = {
      name: 'Slow Jamz Gallery',
      address: 'Slow Jamz Gallery, 2448 E. 8th Street',
      city: null,
      state: null,
      country: null,
    };
    assert.equal(venueHasMapLinkDestination(slowJamz), true);
    assert.equal(
      venueMapLinkQuery(slowJamz, ['Los Angeles']),
      'Slow Jamz Gallery, 2448 E. 8th Street, Los Angeles'
    );
    assert.deepEqual(
      venueGeocodeQueries(slowJamz, ['Los Angeles']),
      ['Slow Jamz Gallery, 2448 E. 8th Street, Los Angeles']
    );
    assert.deepEqual(
      venuePinGeocodeQueries(slowJamz, ['losangeles']),
      ['Slow Jamz Gallery, 2448 E. 8th Street, Los Angeles']
    );
  });

  it('uses the event list city, not the venue city field', () => {
    assert.equal(
      venueMapLinkQuery(
        {
          name: 'Slow Jamz Gallery',
          address: 'Slow Jamz Gallery, 2448 E. 8th Street',
          city: 'Santa Monica',
        },
        ['Los Angeles']
      ),
      'Slow Jamz Gallery, 2448 E. 8th Street, Los Angeles'
    );
  });

  it('does not append a city when the address already names another city', () => {
    assert.equal(
      venueMapLinkQuery(
        {
          name: "Pappy & Harriet's",
          address: "Pappy & Harriet's, Pioneertown, CA, USA",
          city: 'Pioneertown',
        },
        ['Los Angeles']
      ),
      "Pappy & Harriet's, Pioneertown, CA, USA"
    );
  });

  it('does not turn an empty address into a city-only lookup', () => {
    assert.equal(venueMapLinkQuery(loveHour, ['Los Angeles']), null);
    assert.deepEqual(venuePinGeocodeQueries(loveHour, ['Los Angeles']), []);
    assert.deepEqual(venueGeocodeQueries(loveHour, ['Los Angeles']), []);
  });

  it('does not guess a city when the event list city is missing', () => {
    assert.equal(
      venueMapLinkQuery({
        name: 'Slow Jamz Gallery',
        address: 'Slow Jamz Gallery, 2448 E. 8th Street',
        city: null,
      }),
      'Slow Jamz Gallery, 2448 E. 8th Street'
    );
  });

  it('does not link Love Hour when address is empty, even with a city pin', () => {
    assert.equal(venueHasMapLinkDestination(loveHour), false);
    assert.equal(venueMapLinkQuery(loveHour), null);
    assert.equal(
      venueHasMapLinkDestination(loveHour, ['Los Angeles']),
      false
    );
    assert.equal(venueMapLinkQuery(loveHour, ['Los Angeles']), null);
  });

  it('does not link name+region without a street', () => {
    const venue = {
      name: 'Blue Note',
      address: null,
      city: 'Tokyo',
      country: 'Japan',
    };
    assert.equal(venueHasMapLinkDestination(venue), false);
    assert.equal(venueMapLinkQuery(venue), null);
  });

  it('does not link coords-only venues', () => {
    const venue = {
      name: 'Club Harlem',
      address: null,
      city: null,
      latitude: 35.75,
      longitude: 139.7,
    };
    assert.equal(venueHasMapLinkDestination(venue), false);
    assert.equal(venueMapLinkQuery(venue), null);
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
