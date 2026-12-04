// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  CITY_CENTERS,
  mergeRegistryCityCenters,
  OUT_OF_REGION_MILES,
  cityCenterForLocation,
  coordsFromVenue,
  eventIsOutsideRegion,
  haversineMiles,
  isOutsideRegion,
  outOfRegionMilesForLocation,
  sortInRegionFirst,
} from './cityRegion.ts';

test('city centers exist for the four shipped cities', () => {
  assert.ok(CITY_CENTERS.mexicocity);
  assert.ok(CITY_CENTERS.losangeles);
  assert.ok(CITY_CENTERS.berlin);
  assert.ok(CITY_CENTERS.bali);
  assert.equal(OUT_OF_REGION_MILES, 20);
});

test('cityCenterForLocation matches slug forms of city names', () => {
  assert.deepEqual(
    cityCenterForLocation('Los Angeles'),
    CITY_CENTERS.losangeles
  );
  assert.deepEqual(
    cityCenterForLocation('losangeles'),
    CITY_CENTERS.losangeles
  );
  assert.deepEqual(
    cityCenterForLocation('Mexico City'),
    CITY_CENTERS.mexicocity
  );
  assert.equal(cityCenterForLocation('Unknownville'), null);
  assert.equal(cityCenterForLocation(null), null);
});

test('haversineMiles is ~0 for the same point', () => {
  const p = CITY_CENTERS.losangeles;
  assert.ok(haversineMiles(p, p) < 0.01);
});

test('Santa Monica is inside 20 miles of Downtown LA; Riverside is outside', () => {
  const la = CITY_CENTERS.losangeles;
  // Santa Monica pier area
  const santaMonica = { lat: 34.0195, lng: -118.4912 };
  // Riverside downtown
  const riverside = { lat: 33.9806, lng: -117.3755 };
  assert.ok(haversineMiles(la, santaMonica) < OUT_OF_REGION_MILES);
  assert.ok(haversineMiles(la, riverside) > OUT_OF_REGION_MILES);
  assert.equal(isOutsideRegion(santaMonica, 'Los Angeles'), false);
  assert.equal(isOutsideRegion(riverside, 'Los Angeles'), true);
});

test('isOutsideRegion is false when coords or city center are missing', () => {
  assert.equal(isOutsideRegion(null, 'Los Angeles'), false);
  assert.equal(
    isOutsideRegion(CITY_CENTERS.losangeles, 'Nowhere'),
    false
  );
  assert.equal(isOutsideRegion({ lat: NaN, lng: -118 }, 'Los Angeles'), false);
});

test('coordsFromVenue reads latitude/longitude or lat/lng', () => {
  assert.deepEqual(coordsFromVenue({ latitude: 1, longitude: 2 }), {
    lat: 1,
    lng: 2,
  });
  assert.deepEqual(coordsFromVenue({ lat: 3, lng: 4 }), { lat: 3, lng: 4 });
  assert.equal(coordsFromVenue({ latitude: null, longitude: 2 }), null);
  assert.equal(coordsFromVenue(null), null);
});

test('sortInRegionFirst keeps relative order inside each group', () => {
  const items = [
    { id: 'a', out: false },
    { id: 'b', out: true },
    { id: 'c', out: false },
    { id: 'd', out: true },
    { id: 'e', out: false },
  ];
  const sorted = sortInRegionFirst(items, (x) => x.out);
  assert.deepEqual(
    sorted.map((x) => x.id),
    ['a', 'c', 'e', 'b', 'd']
  );
});

test('sortInRegionFirst returns the same array when nothing is outside', () => {
  const items = [{ id: 1 }, { id: 2 }];
  assert.equal(
    sortInRegionFirst(items, () => false),
    items
  );
});

test('eventIsOutsideRegion uses venue coords against the city page', () => {
  const riversideEvent = {
    venue: { latitude: 33.9806, longitude: -117.3755 },
  };
  const santaMonicaEvent = {
    venue: { latitude: 34.0195, longitude: -118.4912 },
  };
  assert.equal(eventIsOutsideRegion(riversideEvent, 'Los Angeles'), true);
  assert.equal(eventIsOutsideRegion(santaMonicaEvent, 'Los Angeles'), false);
  assert.equal(
    eventIsOutsideRegion({ venue: {} }, 'Los Angeles'),
    false
  );
});

test('registry centers merge into cityCenterForLocation', () => {
  mergeRegistryCityCenters([], { replace: true });
  assert.equal(cityCenterForLocation('Bogotá'), null);
  mergeRegistryCityCenters([
    { name: 'Bogotá', lat: 4.711, lng: -74.0721 },
  ]);
  assert.deepEqual(cityCenterForLocation('Bogotá'), {
    lat: 4.711,
    lng: -74.0721,
  });
  mergeRegistryCityCenters([], { replace: true });
});

test('per-city out_of_region_miles drives isOutsideRegion (Phase 4)', () => {
  mergeRegistryCityCenters([], { replace: true });
  assert.equal(outOfRegionMilesForLocation('Los Angeles'), OUT_OF_REGION_MILES);
  assert.equal(outOfRegionMilesForLocation('Tokyo'), OUT_OF_REGION_MILES);

  // Tokyo pin ≈ Shibuya; Yokohama ~17 miles — inside a 20-mile default,
  // outside a tight 10-mile threshold. Display/sort only.
  const tokyo = { lat: 35.6595, lng: 139.7004 };
  const yokohama = { lat: 35.4437, lng: 139.638 };
  mergeRegistryCityCenters([
    {
      name: 'Tokyo',
      lat: tokyo.lat,
      lng: tokyo.lng,
      out_of_region_miles: 10,
    },
  ]);
  assert.equal(outOfRegionMilesForLocation('Tokyo'), 10);
  assert.ok(haversineMiles(tokyo, yokohama) > 10);
  assert.ok(haversineMiles(tokyo, yokohama) < 20);
  assert.equal(isOutsideRegion(yokohama, 'Tokyo'), true);
  // Explicit override still wins when callers pass a threshold.
  assert.equal(isOutsideRegion(yokohama, 'Tokyo', 40), false);

  // Wider threshold keeps Yokohama in-region.
  mergeRegistryCityCenters([
    {
      name: 'Tokyo',
      lat: tokyo.lat,
      lng: tokyo.lng,
      out_of_region_miles: 40,
    },
  ]);
  assert.equal(isOutsideRegion(yokohama, 'Tokyo'), false);
  mergeRegistryCityCenters([], { replace: true });
});
