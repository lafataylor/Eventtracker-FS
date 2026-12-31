// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  acceptAllSuggestions,
  acceptSelectedSuggestions,
  addManualAlias,
  aliasKeySet,
  aliasesForSave,
  clearAliasSelection,
  formatAliasLines,
  mergeAliasLine,
  mergeAliasLines,
  normalizeAliasList,
  parseAliasLines,
  pendingSuggestions,
  removeAlias,
  removeSelectedAliases,
  selectAllAliasKeys,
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
const mapSrc = readFileSync(
  join(here, '../components/Admin/CityCoverageMap.tsx'),
  'utf8'
);
const adminPageSrc = readFileSync(
  join(here, '../pages/admin/accounts/index.tsx'),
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

test('chip helpers: remove, select all, clear, manual add, save', () => {
  assert.deepEqual(normalizeAliasList(['A', 'a', 'B']), ['A', 'B']);
  assert.deepEqual(removeAlias(['Shibuya', 'Harajuku'], 'shibuya'), [
    'Harajuku',
  ]);
  assert.deepEqual([...selectAllAliasKeys(['Shibuya', 'Harajuku'])].sort(), [
    'harajuku',
    'shibuya',
  ]);
  assert.equal(clearAliasSelection().size, 0);
  assert.deepEqual(addManualAlias(['Tokyo'], 'Shibuya'), ['Tokyo', 'Shibuya']);
  assert.equal(addManualAlias(['Tokyo'], 'tokyo'), null);
  assert.equal(addManualAlias(['Tokyo'], '  '), null);
  // LAF-162: Save keeps every listed chip; selection does not gate the PUT.
  assert.deepEqual(
    aliasesForSave(['Shibuya', 'Harajuku', 'Osaka'], new Set(['harajuku'])),
    ['Shibuya', 'Harajuku', 'Osaka']
  );
  assert.deepEqual(
    aliasesForSave(['Shibuya'], clearAliasSelection()),
    ['Shibuya']
  );
  // Pending Add alias… text flushes into the saved list on Save.
  assert.deepEqual(
    aliasesForSave(['Shibuya'], new Set(['shibuya']), 'capital'),
    ['Shibuya', 'capital']
  );
  assert.deepEqual(
    aliasesForSave(['Shibuya'], null, 'shibuya'),
    ['Shibuya']
  );
  assert.deepEqual(
    removeSelectedAliases(
      ['Shibuya', 'Harajuku', 'Osaka'],
      new Set(['harajuku'])
    ),
    ['Shibuya', 'Osaka']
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

test('NewCityDialog LAF-150: map, single coverage radius, alias chips', () => {
  assert.match(dialogSrc, /Edit city/);
  assert.match(dialogSrc, /Save city/);
  assert.match(dialogSrc, /Coverage radius/);
  assert.match(dialogSrc, /formatCoverageMilesLabel/);
  assert.match(dialogSrc, /DEFAULT_COVERAGE_RADIUS_MILES/);
  assert.match(dialogSrc, /CityCoverageMap/);
  assert.match(dialogSrc, /Location aliases/);
  assert.match(dialogSrc, /Regenerate/);
  assert.match(dialogSrc, /Select all/);
  assert.match(dialogSrc, /Clear all/);
  assert.match(dialogSrc, /Remove selected/);
  assert.match(dialogSrc, /Add alias/);
  assert.match(dialogSrc, /coverage_radius_miles/);
  assert.match(dialogSrc, /out_of_region_miles/);
  assert.match(dialogSrc, /radius_miles/);
  // Unified setting: no separate out-of-region field in the UI.
  assert.doesNotMatch(dialogSrc, /Out-of-region miles/);
  assert.doesNotMatch(dialogSrc, /Latitude/);
  assert.doesNotMatch(dialogSrc, /Longitude/);
  assert.doesNotMatch(dialogSrc, /coverage_radius_km/);
  assert.match(adminServiceSrc, /radius_miles/);
  assert.match(adminServiceSrc, /out_of_region_miles/);
});

test('LAF-162 Edit city: name editable, previous_name + pending alias on save', () => {
  // City name must stay editable so Tokyo → Capital can reach the PUT body.
  assert.doesNotMatch(dialogSrc, /readOnly=\{isEdit\}/);
  assert.match(dialogSrc, /previous_name:\s*initialCity\?\.name/);
  assert.match(dialogSrc, /aliasesForSave\(\s*aliases,\s*selectedAliasKeys,\s*manualAlias/);
  assert.match(adminServiceSrc, /previous_name\?:/);
  assert.match(adminPageSrc, /followSelection/);
  assert.match(adminPageSrc, /setCityRows/);
});

test('CityCoverageMap: draggable pin + live coverage circle', () => {
  assert.match(mapSrc, /AdvancedMarker/);
  assert.match(mapSrc, /draggable/);
  assert.match(mapSrc, /onDragEnd/);
  assert.match(mapSrc, /Circle/);
  assert.match(mapSrc, /milesToMeters/);
});

test('New city dialog shows the resolved timezone and allows an override', () => {
  assert.match(dialogSrc, /timezone/);
  assert.match(dialogSrc, /admin\/cities\/timezone|lookupAdminCityTimezone|city timezone/i);
  assert.match(dialogSrc, /aria-label=["']City timezone["']/);
});

test('Manage Accounts offers Edit city and reuses PUT cities API', () => {
  assert.match(adminPageSrc, /Edit city/);
  assert.match(adminPageSrc, /canEditSelectedCityAliases/);
  assert.match(adminPageSrc, /findEditableCityRow/);
  assert.match(adminPageSrc, /initialCity=\{editingCity\}/);
  assert.match(adminPageSrc, /onUpdated=\{onCityUpdated\}/);
  assert.match(adminServiceSrc, /export function updateAdminCity/);
  assert.match(adminServiceSrc, /admin\/cities\//);
});
