// Run: npm test
// Public Filter location suggestions only — admin city UI is the accordion.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { locationFilterSuggestions } from './adminEventLocationFilter.ts';

const here = dirname(fileURLToPath(import.meta.url));
const constantsSrc = readFileSync(join(here, 'constants.ts'), 'utf8');
const filterSrc = readFileSync(
  join(here, '../components/Filter/Filter.tsx'),
  'utf8'
);

const event = (partial: Record<string, unknown>) => partial as any;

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

test('adminPropertyOptions does not include Event Location', () => {
  const adminBlock = constantsSrc.match(
    /adminPropertyOptions[\s\S]*?];/
  )?.[0];
  assert.ok(adminBlock);
  assert.doesNotMatch(adminBlock!, /value:\s*'location'/);
  // Public propertyOptions still has location free-text.
  assert.match(constantsSrc, /propertyOptions[\s\S]*value:\s*'location'/);
});

test('public Filter keeps opaque location suggestions; no admin city Select', () => {
  assert.match(filterSrc, /locationFilterSuggestions/);
  assert.match(filterSrc, /adminLocationSuggestionsClass/);
  assert.doesNotMatch(filterSrc, /main-filter_input_bg/);
  assert.doesNotMatch(filterSrc, /adminEventCityOptions/);
  assert.doesNotMatch(filterSrc, /eventMatchesLocationFilter/);
});
