// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  coordsFromGeocodePayload,
  isGeocodeableAddress,
  isPlaceholderCaliforniaCenter,
  PLACEHOLDER_CALIFORNIA_CENTER,
  isFinishedVenuePin,
  isLosAngelesCityGeocodePin,
} from './geocodeConstants.ts';

test('placeholder California center is the Fresno-area pin from the bug', () => {
  assert.equal(PLACEHOLDER_CALIFORNIA_CENTER.lat, 36.7783);
  assert.equal(PLACEHOLDER_CALIFORNIA_CENTER.lng, -119.4179);
  assert.equal(isPlaceholderCaliforniaCenter(PLACEHOLDER_CALIFORNIA_CENTER), true);
  assert.equal(isPlaceholderCaliforniaCenter({ lat: 34.05, lng: -118.24 }), false);
  assert.equal(isPlaceholderCaliforniaCenter(null), false);
});

test('Los Angeles city geocode pin is not a finished venue pin', () => {
  const cityPin = { lat: 34.0549076, lng: -118.242643 };
  const rounded = { lat: 34.054908, lng: -118.242643 };
  const registryCenter = { lat: 34.0522, lng: -118.2437 };
  const loveHour = { lat: 34.0643252, lng: -118.3085956 };
  const postMix = { lat: 34.1015481, lng: -118.3135006 };

  assert.equal(isLosAngelesCityGeocodePin(cityPin), true);
  assert.equal(isLosAngelesCityGeocodePin(rounded), true);
  assert.equal(isLosAngelesCityGeocodePin(registryCenter), false);
  assert.equal(isLosAngelesCityGeocodePin(loveHour), false);
  assert.equal(isLosAngelesCityGeocodePin(postMix), false);
  assert.equal(isLosAngelesCityGeocodePin(null), false);

  assert.equal(isFinishedVenuePin(cityPin), false);
  assert.equal(isFinishedVenuePin(PLACEHOLDER_CALIFORNIA_CENTER), false);
  assert.equal(isFinishedVenuePin(loveHour), true);
  assert.equal(isFinishedVenuePin(postMix), true);
  assert.equal(isFinishedVenuePin(registryCenter), true);
  assert.equal(isFinishedVenuePin(null), false);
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
