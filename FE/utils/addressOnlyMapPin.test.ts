// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const eventDetailsSrc = readFileSync(
  join(here, '../components/Dashboard/EventDetails.tsx'),
  'utf8'
);
const eventCreateSrc = readFileSync(
  join(here, '../components/Admin/EventCreate.tsx'),
  'utf8'
);
const mapDialogActionSrc = readFileSync(
  join(here, '../store/actions/mapDialog.ts'),
  'utf8'
);
const mapDialogSrc = readFileSync(
  join(here, '../components/Dashboard/MapDialog.tsx'),
  'utf8'
);
const eventsSectionSrc = readFileSync(
  join(here, '../components/Dashboard/EventsSection.tsx'),
  'utf8'
);

test('EventDetails venue tap stays disabled unless a street address exists', () => {
  assert.match(eventDetailsSrc, /venueHasMapLinkDestination/);
  assert.match(eventDetailsSrc, /canOpenVenueMap/);
  assert.match(
    eventDetailsSrc,
    /canOpenVenueMap\s*\?\s*' hover:underline/
  );
  assert.match(
    eventDetailsSrc,
    /if \(!isEdit && canOpenVenueMap\) openMap\(\)/
  );
  // Love Hour has no street: tapping the venue must not open the map.
  assert.match(
    eventDetailsSrc,
    /if \(!fullAddress\) return;/
  );
  assert.doesNotMatch(eventDetailsSrc, /coordsFromVenue\(venue\)/);
});

test('opening the event map looks up the address and ignores stored pins', () => {
  assert.match(eventDetailsSrc, /showMap\(fullAddress, null/);
  assert.match(mapDialogActionSrc, /geocodeLocation\(street\)/);
  assert.doesNotMatch(
    mapDialogActionSrc,
    /if \(known\) return;/
  );
});

test('event map lookup adds the list city when the street has none', () => {
  assert.match(
    eventDetailsSrc,
    /venueMapLinkQuery\(\s*venue,\s*\[/
  );
  assert.match(eventDetailsSrc, /forLocation/);
  assert.match(
    eventsSectionSrc,
    /venuePinGeocodeQueries\(\s*event\.venue/
  );
  assert.match(eventsSectionSrc, /event\.forLocation/);
  assert.match(
    eventCreateSrc,
    /venueMapLinkQuery\(\s*eventDetailsDialog\.event\.venue,\s*\[/
  );
});

test('MapDialog does not treat stored seed coords as the pin', () => {
  assert.doesNotMatch(
    mapDialogSrc,
    /const usableSeed = isFinishedVenuePin\(seedCoords\)/
  );
});

test('admin event sheets do not open the map from city when address is empty', () => {
  assert.match(eventCreateSrc, /venueHasMapLinkDestination|venueMapLinkQuery/);
  assert.doesNotMatch(
    eventCreateSrc,
    /coordsFromVenue\(eventDetailsDialog\.event\.venue\)/
  );
});

test('day map looks up the street and skips empty-address venues', () => {
  assert.match(eventsSectionSrc, /venuePinGeocodeQueries/);
  assert.doesNotMatch(
    eventsSectionSrc,
    /name\+city/
  );
});
