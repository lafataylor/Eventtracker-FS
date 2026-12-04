// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  acceptAllSuggestions,
  acceptSelectedSuggestions,
  aliasKeySet,
  formatAliasLines,
  mergeAliasLine,
  mergeAliasLines,
  parseAliasLines,
  pendingSuggestions,
  toggleSuggestionSelection,
} from './cityAliasEditor.ts';
import {
  ALL_CITIES,
  NEW_CITY_OPTION,
  canEditSelectedCityAliases,
  findEditableCityRow,
} from './manageAccountsUi.ts';

const here = dirname(fileURLToPath(import.meta.url));
const dialogSrc = readFileSync(
  join(here, '../components/Admin/NewCityDialog.tsx'),
  'utf8'
);
const adminPageSrc = readFileSync(
  join(here, '../pages/admin/index.tsx'),
  'utf8'
);
const adminServiceSrc = readFileSync(
  join(here, '../services/lib/admin.tsx'),
  'utf8'
);

test('parseAliasLines splits commas/newlines and dedupes case-insensitively', () => {
  assert.deepEqual(parseAliasLines('Shibuya\nHarajuku, shibuya;  Shimokitazawa'), [
    'Shibuya',
    'Harajuku',
    'Shimokitazawa',
  ]);
  assert.deepEqual(parseAliasLines('  \n,'), []);
});

test('formatAliasLines and mergeAliasLine keep first spelling', () => {
  assert.equal(formatAliasLines(['Tokyo', 'Shibuya', 'tokyo']), 'Tokyo\nShibuya');
  assert.equal(mergeAliasLine('Tokyo', 'Shibuya'), 'Tokyo\nShibuya');
  assert.equal(mergeAliasLine('Tokyo\nShibuya', 'shibuya'), 'Tokyo\nShibuya');
});

test('accept all / selected / pending / clear-selection helpers', () => {
  const suggestions = ['Shibuya', 'Harajuku', 'Osaka'];
  const afterAll = acceptAllSuggestions('Tokyo', suggestions);
  assert.equal(afterAll, 'Tokyo\nShibuya\nHarajuku\nOsaka');

  const selected = new Set(['harajuku', 'osaka']);
  const afterSelected = acceptSelectedSuggestions(
    'Tokyo\nShibuya',
    suggestions,
    selected
  );
  assert.equal(afterSelected, 'Tokyo\nShibuya\nHarajuku\nOsaka');

  // Empty selection is a no-op.
  assert.equal(
    acceptSelectedSuggestions('Tokyo', suggestions, new Set()),
    'Tokyo'
  );

  const pending = pendingSuggestions('Tokyo\nShibuya', suggestions);
  assert.deepEqual(pending, ['Harajuku', 'Osaka']);

  const keys = aliasKeySet('Tokyo\nShibuya');
  assert.ok(keys.has('tokyo'));
  assert.ok(keys.has('shibuya'));
  assert.equal(keys.has('harajuku'), false);
});

test('toggleSuggestionSelection flips lowercased keys', () => {
  let selected = toggleSuggestionSelection(new Set(), 'Shibuya');
  assert.deepEqual([...selected], ['shibuya']);
  selected = toggleSuggestionSelection(selected, 'Shibuya');
  assert.equal(selected.size, 0);
  selected = toggleSuggestionSelection(selected, '  ');
  assert.equal(selected.size, 0);
});

test('mergeAliasLines skips empties and existing', () => {
  assert.equal(
    mergeAliasLines('A', ['', 'B', 'a', 'C']),
    'A\nB\nC'
  );
});

test('canEditSelectedCityAliases only for concrete metros', () => {
  assert.equal(canEditSelectedCityAliases(ALL_CITIES), false);
  assert.equal(canEditSelectedCityAliases(NEW_CITY_OPTION), false);
  assert.equal(canEditSelectedCityAliases('general'), false);
  assert.equal(canEditSelectedCityAliases(''), false);
  assert.equal(canEditSelectedCityAliases('Tokyo'), true);
  assert.equal(canEditSelectedCityAliases('Los Angeles'), true);
});

test('findEditableCityRow matches name case-insensitively', () => {
  const rows = [
    { id: 1, name: 'Tokyo', aliases: ['Shibuya'] },
    { id: null, name: 'Los Angeles', aliases: ['DTLA'] },
  ];
  assert.equal(findEditableCityRow(rows, 'tokyo')?.id, 1);
  assert.equal(findEditableCityRow(rows, 'LOS ANGELES')?.name, 'Los Angeles');
  assert.equal(findEditableCityRow(rows, 'Berlin'), null);
});

test('NewCityDialog wires Accept all / Accept selected / Clear', () => {
  assert.match(dialogSrc, /Accept all/);
  assert.match(dialogSrc, /Accept selected/);
  assert.match(dialogSrc, />\s*Clear\s*</);
  assert.match(dialogSrc, /acceptAllSuggestions/);
  assert.match(dialogSrc, /acceptSelectedSuggestions/);
  assert.match(dialogSrc, /toggleSuggestionSelection/);
  assert.match(dialogSrc, /updateAdminCity/);
  assert.match(dialogSrc, /Edit aliases/);
  assert.match(dialogSrc, /Save aliases/);
});

test('NewCityDialog Phase 3: coverage radius + Places/OSM Suggest', () => {
  assert.match(dialogSrc, /Coverage radius \(miles\)/);
  assert.match(dialogSrc, /coverage_radius_miles/);
  assert.match(dialogSrc, /Suggest neighborhoods/);
  assert.match(dialogSrc, /radius_miles/);
  assert.match(dialogSrc, /OSM/);
  assert.match(dialogSrc, /Leave blank for ~25 miles/);
  assert.doesNotMatch(dialogSrc, /coverage_radius_km/);
  assert.doesNotMatch(dialogSrc, /kilometers/);
  assert.match(adminServiceSrc, /radius_miles/);
  assert.match(adminServiceSrc, /suggestion_sources/);
});

test('NewCityDialog Phase 4: out-of-region miles field', () => {
  assert.match(dialogSrc, /Out-of-region miles/);
  assert.match(dialogSrc, /out_of_region_miles/);
  assert.match(dialogSrc, /Does not delete events/);
  assert.match(adminServiceSrc, /out_of_region_miles/);
});

test('Manage Accounts offers Edit aliases and reuses PUT cities API', () => {
  assert.match(adminPageSrc, /Edit aliases/);
  assert.match(adminPageSrc, /canEditSelectedCityAliases/);
  assert.match(adminPageSrc, /findEditableCityRow/);
  assert.match(adminPageSrc, /initialCity=\{editingCity\}/);
  assert.match(adminPageSrc, /onUpdated=\{onCityUpdated\}/);
  assert.match(adminServiceSrc, /export function updateAdminCity/);
  assert.match(adminServiceSrc, /admin\/cities\//);
});
