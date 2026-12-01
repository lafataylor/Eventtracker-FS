// Run: npm test
// Admin events Filter location: city and/or venue name (and address /
// forLocation), null-safe, matching public filter_events fields.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  eventMatchesLocationFilter,
  locationFilterSuggestions,
} from './adminEventLocationFilter.ts';

const here = dirname(fileURLToPath(import.meta.url));
const constantsSrc = readFileSync(join(here, 'constants.ts'), 'utf8');
const eventsPageSrc = readFileSync(
  join(here, '../pages/admin/events/index.tsx'),
  'utf8'
);
const filterSrc = readFileSync(
  join(here, '../components/Filter/Filter.tsx'),
  'utf8'
);

const event = (partial: Record<string, unknown>) => partial as any;

test('empty needle matches every event', () => {
  assert.equal(eventMatchesLocationFilter(event({ venue: null }), ''), true);
  assert.equal(
    eventMatchesLocationFilter(event({ venue: { name: 'Outline' } }), '  '),
    true
  );
});

test('matches venue name case-insensitively', () => {
  const e = event({ venue: { name: 'Club Tee Gee' } });
  assert.equal(eventMatchesLocationFilter(e, 'tee gee'), true);
  assert.equal(eventMatchesLocationFilter(e, 'OUTLINE'), false);
});

test('matches venue city', () => {
  const e = event({ venue: { city: 'Los Angeles' } });
  assert.equal(eventMatchesLocationFilter(e, 'los angeles'), true);
  assert.equal(eventMatchesLocationFilter(e, 'berlin'), false);
});

test('matches venue address', () => {
  const e = event({ venue: { address: 'Tonala 308, Roma Sur' } });
  assert.equal(eventMatchesLocationFilter(e, 'roma sur'), true);
});

test('matches forLocation metro tag', () => {
  const e = event({ forLocation: 'Mexico City', venue: null });
  assert.equal(eventMatchesLocationFilter(e, 'mexico'), true);
  assert.equal(eventMatchesLocationFilter(e, 'bali'), false);
});

test('null venue and missing fields do not throw', () => {
  assert.equal(eventMatchesLocationFilter(event({}), 'anywhere'), false);
  assert.equal(
    eventMatchesLocationFilter(
      event({ venue: { name: null, city: null } }),
      'x'
    ),
    false
  );
});

test('suggestions prefer unique name/city/address/forLocation, filtered', () => {
  const events = [
    event({
      venue: { name: 'Outline', city: 'Berlin', address: 'Hauptstr 1' },
      forLocation: 'Berlin',
    }),
    event({
      venue: { name: 'Outline', city: 'Berlin', address: null },
      forLocation: 'Berlin',
    }),
    event({
      venue: { name: 'Zócalo', city: 'Mexico City', address: null },
      forLocation: 'Mexico City',
    }),
  ];

  const all = locationFilterSuggestions(events, '');
  assert.deepEqual(
    all.filter((s) => s === 'Outline').length,
    1,
    'dedupe venue name'
  );
  assert.ok(all.includes('Berlin'));
  assert.ok(all.includes('Mexico City'));
  assert.ok(all.includes('Zócalo'));
  assert.ok(all.includes('Hauptstr 1'));

  const berlinOnly = locationFilterSuggestions(events, 'ber');
  assert.ok(berlinOnly.every((s) => s.toLowerCase().includes('ber')));
  assert.ok(berlinOnly.includes('Berlin'));
  assert.ok(!berlinOnly.includes('Mexico City'));
});

test('suggestions skip null addresses without crashing', () => {
  assert.deepEqual(
    locationFilterSuggestions(
      [event({ venue: { name: null, city: null, address: null } })],
      'anything'
    ),
    []
  );
});

test('adminPropertyOptions includes location', () => {
  assert.match(constantsSrc, /value:\s*'location'/);
  assert.match(constantsSrc, /label:\s*'Event Location'/);
  assert.match(constantsSrc, /adminPropertyOptions[\s\S]*location/);
});

test('admin events default sort is start date ascending (soonest first)', () => {
  assert.match(
    constantsSrc,
    /defaultAdminEventsSort[\s\S]*value:\s*'start_date_asc'/
  );
  assert.match(eventsPageSrc, /useState\(Constants\.defaultAdminEventsSort\)/);
});

test('admin Filter apply path wires location matching', () => {
  assert.match(filterSrc, /eventMatchesLocationFilter/);
  assert.match(filterSrc, /filter\.type === 'location'/);
  assert.match(filterSrc, /locationFilterSuggestions/);
});

test('location suggestions list uses opaque admin helper, not dead bg token', () => {
  // bg-main-filter_input_bg was never in the Tailwind theme — transparent.
  assert.match(filterSrc, /adminLocationSuggestionsClass/);
  assert.doesNotMatch(filterSrc, /main-filter_input_bg/);
});
