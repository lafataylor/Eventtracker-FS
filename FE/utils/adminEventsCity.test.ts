// Run: npm test
// Admin Manage Events city dropdown: All + four cities, remember, page params.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  ADMIN_EVENTS_ALL_CITIES,
  ADMIN_EVENTS_CITIES,
  ADMIN_EVENTS_CITY_SECTIONS,
  ADMIN_EVENTS_PAGE_SIZE,
  adminEventsForExpandedCity,
  adminFilterRulesToQuery,
  buildAdminEventsCityOptions,
  buildAdminEventsListParams,
  eventMatchesAdminEventsCity,
  filterAdminEventsByCity,
  filterAdminEventsCityOptions,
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
const citySelectSrc = readFileSync(
  join(here, '../components/Admin/AdminEventsCitySelect.tsx'),
  'utf8'
);
const adminServiceSrc = readFileSync(
  join(here, '../services/lib/admin.tsx'),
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
  assert.equal(ADMIN_EVENTS_PAGE_SIZE, 25);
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

test('filter helpers and page params', () => {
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
  assert.deepEqual(adminEventsForExpandedCity(events, ''), []);

  const params = buildAdminEventsListParams({
    city: 'Los Angeles',
    offset: 25,
    sort: 'start_date_asc',
    q: 'leaf',
    account: 'la_poster',
  });
  assert.equal(params.city, 'Los Angeles');
  assert.equal(params.limit, 25);
  assert.equal(params.offset, 25);
  assert.equal(params.q, 'leaf');
  assert.equal(params.account, 'la_poster');
});

test('admin filter rules map to query params', () => {
  const q = adminFilterRulesToQuery([
    { type: 'account', condition: 'equal', values: ['la_poster'] },
    { type: 'run', condition: 'equal', values: [{ value: 'lastRun' }] },
    {
      type: 'date',
      condition: 'between',
      values: ['11/01/2026', '11/30/2026'],
    },
  ]);
  assert.equal(q.account, 'la_poster');
  assert.equal(q.run, 'lastRun');
  assert.equal(q.date_from, '11/01/2026');
  assert.equal(q.date_to, '11/30/2026');
});

test('build and search city options from API summary', () => {
  const options = buildAdminEventsCityOptions([
    { city: 'all', label: 'All cities', count: 10 },
    { city: 'Los Angeles', count: 4 },
    { city: 'Berlin', count: 6 },
    { city: 'Bogotá', count: 2 },
  ]);
  assert.equal(options[0].count, 10);
  assert.equal(options.find((o) => o.value === 'Los Angeles')?.count, 4);
  assert.equal(options.find((o) => o.value === 'Bogotá')?.count, 2);
  // API row order is the source of truth (registry may add cities).
  assert.equal(
    options.some((o) => o.value === 'Bali'),
    false
  );

  const filtered = filterAdminEventsCityOptions(options, 'ber');
  assert.deepEqual(
    filtered.map((o) => o.value),
    ['Berlin']
  );

  const fallback = buildAdminEventsCityOptions([]);
  assert.deepEqual(
    fallback.map((o) => o.value),
    [ADMIN_EVENTS_ALL_CITIES, ...ADMIN_EVENTS_CITIES]
  );
});

test('remember last selected city in storage', () => {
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
  // Admin-added registry cities must survive a refresh even before the
  // builtin list knows them (LAF-141).
  writeRememberedAdminEventsCity('Bogotá', storage);
  assert.equal(readRememberedAdminEventsCity(storage), 'Bogotá');
  writeRememberedAdminEventsCity('', storage);
  assert.equal(
    readRememberedAdminEventsCity(storage),
    ADMIN_EVENTS_ALL_CITIES
  );
});

test('admin Filters no longer offer Event Location (dropdown is the selector)', () => {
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

test('admin events page wires city dropdown + paged fetch', () => {
  assert.match(eventsPageSrc, /AdminEventsCitySelect/);
  assert.match(eventsPageSrc, /chromeHidden=\{chromeHidden\}/);
  assert.match(eventsPageSrc, /readRememberedAdminEventsCity/);
  assert.match(eventsPageSrc, /writeRememberedAdminEventsCity/);
  assert.match(eventsPageSrc, /readAdminEventsSummary/);
  assert.match(eventsPageSrc, /readAdminEventsPage/);
  assert.match(eventsPageSrc, /ADMIN_EVENTS_PAGE_SIZE/);
  assert.match(eventsPageSrc, /has_more|hasMore/);
  // Accordion section map is gone.
  assert.doesNotMatch(eventsPageSrc, /ADMIN_EVENTS_CITY_SECTIONS\.map/);
});

test('city select is searchable orange chrome-stack control with Select slot', () => {
  // LAF-203: attached to hide-on-scroll chrome, not a mid-list pin.
  assert.match(citySelectSrc, /adminEventsDenseCityBarClass/);
  assert.match(citySelectSrc, /chromeHidden/);
  assert.doesNotMatch(citySelectSrc, /\bsticky\b/);
  assert.match(citySelectSrc, /beaming-orange/);
  assert.match(citySelectSrc, /Search cities|search cities|placeholder=.*[Cc]it/);
  assert.match(citySelectSrc, /filterAdminEventsCityOptions/);
});

test('admin service exposes summary + paged event readers', () => {
  assert.match(adminServiceSrc, /readAdminEventsSummary/);
  assert.match(adminServiceSrc, /readAdminEventsPage/);
  assert.match(adminServiceSrc, /summary:\s*['"]cities['"]/);
});
