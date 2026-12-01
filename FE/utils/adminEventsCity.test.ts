// Run: npm test
// Admin Manage Events city accordion: All + four cities, remember, lazy bind.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  ADMIN_EVENTS_ALL_CITIES,
  ADMIN_EVENTS_CITIES,
  ADMIN_EVENTS_CITY_SECTIONS,
  adminEventsForExpandedCity,
  eventMatchesAdminEventsCity,
  filterAdminEventsByCity,
  readRememberedAdminEventsCity,
  writeRememberedAdminEventsCity,
} from './adminEventsCity.ts';

const here = dirname(fileURLToPath(import.meta.url));
const constantsSrc = readFileSync(join(here, 'constants.ts'), 'utf8');
const filterSrc = readFileSync(
  join(here, '../components/Filter/Filter.tsx'),
  'utf8'
);
const eventsPageSrc = readFileSync(
  join(here, '../pages/admin/events/index.tsx'),
  'utf8'
);
const eventsSectionSrc = readFileSync(
  join(here, '../components/Admin/EventsSection.tsx'),
  'utf8'
);

const event = (partial: Record<string, unknown>) => partial as any;

test('sections are All cities then LA / Mexico City / Berlin / Bali', () => {
  assert.deepEqual(
    ADMIN_EVENTS_CITY_SECTIONS.map((s) => s.value),
    [ADMIN_EVENTS_ALL_CITIES, ...ADMIN_EVENTS_CITIES]
  );
  assert.equal(ADMIN_EVENTS_CITY_SECTIONS[0].label, 'All cities');
  assert.deepEqual([...ADMIN_EVENTS_CITIES], [
    'Los Angeles',
    'Mexico City',
    'Berlin',
    'Bali',
  ]);
});

test('All cities matches every event; city matches assigned forLocation', () => {
  const la = event({
    forLocation: 'Los Angeles',
    venue: { name: 'Club Tee Gee' },
  });
  assert.equal(eventMatchesAdminEventsCity(la, ADMIN_EVENTS_ALL_CITIES), true);
  assert.equal(eventMatchesAdminEventsCity(la, 'Los Angeles'), true);
  assert.equal(eventMatchesAdminEventsCity(la, 'los-angeles'), true);
  assert.equal(eventMatchesAdminEventsCity(la, 'Berlin'), false);
  // Venue text is not the city selector — assigned tag only.
  assert.equal(eventMatchesAdminEventsCity(la, 'tee gee'), false);
});

test('comma-separated forLocation and poster fallback', () => {
  const multi = event({ forLocation: 'Los Angeles, Mexico City' });
  assert.equal(eventMatchesAdminEventsCity(multi, 'Mexico City'), true);
  assert.equal(eventMatchesAdminEventsCity(multi, 'Bali'), false);

  const posterOnly = event({
    forLocation: null,
    poster: { forLocation: 'Bali' },
  });
  assert.equal(eventMatchesAdminEventsCity(posterOnly, 'Bali'), true);
});

test('filter + lazy expanded bind', () => {
  const events = [
    event({ id: 1, forLocation: 'Berlin' }),
    event({ id: 2, forLocation: 'Bali' }),
    event({ id: 3, forLocation: 'Berlin' }),
  ];
  assert.equal(filterAdminEventsByCity(events, 'Berlin').length, 2);
  assert.equal(filterAdminEventsByCity(events, ADMIN_EVENTS_ALL_CITIES).length, 3);
  assert.deepEqual(
    adminEventsForExpandedCity(events, 'Bali').map((e) => e.id),
    [2]
  );
  // Collapsed / unknown → empty list bind for lazy mount.
  assert.deepEqual(adminEventsForExpandedCity(events, ''), []);
});

test('remember last expanded city in storage', () => {
  const store = new Map<string, string>();
  const storage = {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => {
      store.set(k, v);
    },
  };
  assert.equal(
    readRememberedAdminEventsCity(storage),
    ADMIN_EVENTS_ALL_CITIES
  );
  writeRememberedAdminEventsCity('Berlin', storage);
  assert.equal(readRememberedAdminEventsCity(storage), 'Berlin');
  writeRememberedAdminEventsCity('not-a-city', storage);
  assert.equal(
    readRememberedAdminEventsCity(storage),
    ADMIN_EVENTS_ALL_CITIES
  );
});

test('admin Filters no longer offer Event Location (accordion is the selector)', () => {
  // adminPropertyOptions must not list location — city UI is the accordion.
  const adminBlock = constantsSrc.match(
    /adminPropertyOptions[\s\S]*?];/
  )?.[0];
  assert.ok(adminBlock);
  assert.doesNotMatch(adminBlock!, /value:\s*'location'/);
  assert.doesNotMatch(filterSrc, /adminEventCityOptions/);
  assert.doesNotMatch(filterSrc, /eventMatchesLocationFilter/);
});

test('admin events default sort is start date ascending (soonest first)', () => {
  assert.match(
    constantsSrc,
    /defaultAdminEventsSort[\s\S]*value:\s*'start_date_asc'/
  );
  assert.match(eventsPageSrc, /useState\(Constants\.defaultAdminEventsSort\)/);
});

test('admin events page wires city accordion helpers', () => {
  assert.match(eventsPageSrc, /ADMIN_EVENTS_CITY_SECTIONS/);
  assert.match(eventsPageSrc, /readRememberedAdminEventsCity/);
  assert.match(eventsPageSrc, /writeRememberedAdminEventsCity/);
  assert.match(eventsPageSrc, /adminEventsForExpandedCity/);
});

test('EventsSection supports controlled expand for exclusive city accordion', () => {
  assert.match(eventsSectionSrc, /expanded\?:/);
  assert.match(eventsSectionSrc, /onExpandedChange\?:/);
});
