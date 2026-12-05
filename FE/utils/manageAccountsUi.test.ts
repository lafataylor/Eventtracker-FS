// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  ALL_CITIES,
  DEFAULT_ACCOUNT_SORT_KEY,
  MANAGE_ACCOUNTS_CITY_KEY,
  NEW_CITY_OPTION,
  accountExistsInCity,
  accountsCitySectionDefaultExpanded,
  accountsDesktopTableGridClass,
  accountsMobileTrackControlsOnTitleRow,
  accountsMobileTrackLabel,
  accountsRowShowsTrackingStatus,
  buildCityOptions,
  canAddWithSelectedCity,
  filterAccountsByCity,
  filterAccountsByKind,
  filterAccountsBySearch,
  formatLastRunLabel,
  igHandleInputAutofillProps,
  isAccountPaused,
  isValidInstagramUsername,
  normalizeUsername,
  parseAccountUsernames,
  parseAccountsFromFollowingList,
  parseAccountsFromImportFile,
  parseLastRunMs,
  readRememberedCity,
  sortManageAccounts,
  writeRememberedCity,
} from './manageAccountsUi.ts';

test('igHandleInputAutofillProps avoids login-field heuristics', () => {
  const props = igHandleInputAutofillProps('manage-accounts-ig-handle');
  assert.equal(props.type, 'search');
  assert.equal(props.name, 'ig-handle');
  assert.equal(props.id, 'manage-accounts-ig-handle');
  assert.equal(props.autoComplete, 'off');
  assert.equal(props.autoCorrect, 'off');
  assert.equal(props.autoCapitalize, 'off');
  assert.equal(props.spellCheck, false);
  assert.equal(props.inputMode, 'search');
  // Must not look like a password-manager username field.
  assert.doesNotMatch(props.name, /user|email|login|password/i);
  assert.doesNotMatch(props.id, /user|email|login|password/i);
});

test('Manage Accounts city sections open collapsed (every index)', () => {
  assert.equal(accountsCitySectionDefaultExpanded(0), false);
  assert.equal(accountsCitySectionDefaultExpanded(1), false);
  assert.equal(accountsCitySectionDefaultExpanded(99), false);
});

test('Tracking status badge/column is gone on mobile and desktop', () => {
  assert.equal(accountsRowShowsTrackingStatus('mobile'), false);
  assert.equal(accountsRowShowsTrackingStatus('desktop'), false);
});

test('mobile feed/stories toggles live on the title row', () => {
  assert.equal(accountsMobileTrackControlsOnTitleRow(), true);
});

test('mobile track labels stay short for the title-row right side', () => {
  assert.equal(accountsMobileTrackLabel('track_feed'), 'Feed');
  assert.equal(accountsMobileTrackLabel('track_stories'), 'Stories');
});

test('desktop accounts table grid has no Status column slot', () => {
  const cls = accountsDesktopTableGridClass();
  assert.match(cls, /grid-cols-\[50px_2fr_1fr_1\.2fr_1\.2fr\]/);
  assert.doesNotMatch(cls, /1\.2fr_1fr\]/);
});

test('normalizeUsername strips @ and lowercases', () => {
  assert.equal(normalizeUsername('@Foo_Bar'), 'foo_bar');
  assert.equal(normalizeUsername('  @@LA.Club  '), 'la.club');
});

test('isValidInstagramUsername rejects bad formats', () => {
  assert.equal(isValidInstagramUsername('ok_user.1'), true);
  assert.equal(isValidInstagramUsername('@ok_user.1'), true);
  assert.equal(isValidInstagramUsername(''), false);
  assert.equal(isValidInstagramUsername('bad name'), false);
  assert.equal(isValidInstagramUsername('no!pe'), false);
  assert.equal(isValidInstagramUsername('.leading'), false);
  assert.equal(isValidInstagramUsername('trailing.'), false);
  assert.equal(isValidInstagramUsername('dou..ble'), false);
  assert.equal(isValidInstagramUsername('a'.repeat(31)), false);
});

test('parseAccountUsernames handles single, bulk, dupes, invalid', () => {
  const parsed = parseAccountUsernames(
    '@Alpha, beta beta\ngamma!; @alpha  ok_user'
  );
  assert.deepEqual(parsed.valid, ['alpha', 'beta', 'ok_user']);
  assert.deepEqual(parsed.invalid, ['gamma!']);
});

test('parseAccountsFromImportFile accepts CSV/txt handle blobs', () => {
  const parsed = parseAccountsFromImportFile(
    '@club.one, club.two\nclub.one\nno!pe,ok_user'
  );
  assert.deepEqual(parsed.valid, ['club.one', 'club.two', 'ok_user']);
  assert.deepEqual(parsed.invalid, ['no!pe']);
});

test('parseAccountsFromFollowingList normalizes Apify payloads', () => {
  assert.deepEqual(parseAccountsFromFollowingList(undefined), {
    valid: [],
    invalid: [],
  });
  assert.deepEqual(parseAccountsFromFollowingList([]), {
    valid: [],
    invalid: [],
  });
  const parsed = parseAccountsFromFollowingList([
    '@Alpha',
    'beta',
    'Alpha',
    'no!pe',
  ]);
  assert.deepEqual(parsed.valid, ['alpha', 'beta']);
  assert.deepEqual(parsed.invalid, ['no!pe']);
});

test('city memory round-trips and defaults to All cities', () => {
  const store: Record<string, string> = {};
  const memory = {
    getItem: (k: string) => (k in store ? store[k] : null),
    setItem: (k: string, v: string) => {
      store[k] = v;
    },
  };
  assert.equal(readRememberedCity(memory), ALL_CITIES);
  writeRememberedCity('Los Angeles', memory);
  assert.equal(store[MANAGE_ACCOUNTS_CITY_KEY], 'Los Angeles');
  assert.equal(readRememberedCity(memory), 'Los Angeles');
  writeRememberedCity(ALL_CITIES, memory);
  assert.equal(readRememberedCity(memory), ALL_CITIES);
});

test('canAddWithSelectedCity blocks All cities', () => {
  assert.equal(canAddWithSelectedCity(ALL_CITIES), false);
  assert.equal(canAddWithSelectedCity('Los Angeles'), true);
  assert.equal(canAddWithSelectedCity(''), false);
});

test('buildCityOptions puts All cities first with total count', () => {
  const options = buildCityOptions([
    { user: 'a', forLocation: 'Los Angeles' },
    { user: 'b', forLocation: 'Los Angeles' },
    { user: 'c', forLocation: 'Berlin' },
    { user: 'd' },
  ]);
  assert.equal(options[0].value, ALL_CITIES);
  assert.equal(options[0].count, 4);
  const la = options.find((o) => o.value === 'Los Angeles');
  assert.equal(la?.count, 2);
  assert.ok(options.some((o) => o.value === 'Mexico City'));
  assert.ok(options.some((o) => o.value === 'general'));
  const last = options[options.length - 1];
  assert.equal(last.value, NEW_CITY_OPTION);
  assert.equal(last.label, 'New city…');
});

test('buildCityOptions accepts registry known cities', () => {
  const options = buildCityOptions([], ['Los Angeles', 'Bogotá']);
  assert.ok(options.some((o) => o.value === 'Bogotá'));
  assert.equal(options[options.length - 1].value, NEW_CITY_OPTION);
});

test('filters: city, kind (feed/stories/paused), search', () => {
  const rows = [
    {
      user: 'feed_only',
      forLocation: 'Bali',
      track_feed: true,
      track_stories: false,
      status: 'Tracking',
    },
    {
      user: 'stories_on',
      forLocation: 'Bali',
      track_feed: false,
      track_stories: true,
      status: 'Tracking',
    },
    {
      user: 'both_off',
      forLocation: 'Berlin',
      track_feed: false,
      track_stories: false,
      status: 'Tracking',
    },
    {
      user: 'status_paused',
      forLocation: 'Berlin',
      track_feed: true,
      track_stories: true,
      status: 'Paused',
    },
  ];

  assert.equal(filterAccountsByCity(rows, ALL_CITIES).length, 4);
  assert.equal(filterAccountsByCity(rows, 'Bali').length, 2);
  assert.equal(filterAccountsByKind(rows, 'feed').length, 2);
  assert.equal(filterAccountsByKind(rows, 'stories').length, 2);
  assert.equal(filterAccountsByKind(rows, 'paused').length, 2);
  assert.ok(isAccountPaused(rows[2]));
  assert.ok(isAccountPaused(rows[3]));
  assert.equal(filterAccountsBySearch(rows, '@FEED').map((r) => r.user)[0], 'feed_only');
});

test('accountExistsInCity is per-city (same handle ok elsewhere)', () => {
  const rows = [{ user: 'club', forLocation: 'Bali' }];
  assert.equal(accountExistsInCity(rows, 'club', 'Bali'), true);
  assert.equal(accountExistsInCity(rows, '@Club', 'Berlin'), false);
});

test('formatLastRunLabel relative times and never', () => {
  const now = Date.parse('2026-11-30T06:00:00Z');
  assert.equal(formatLastRunLabel(null, now), 'Last run: never');
  assert.equal(formatLastRunLabel('', now), 'Last run: never');
  // 2 hours ago as unix seconds
  assert.equal(formatLastRunLabel(String(now / 1000 - 2 * 3600), now), 'Last run: 2h ago');
  assert.equal(formatLastRunLabel(String(now / 1000 - 45 * 60), now), 'Last run: 45m ago');
  assert.equal(formatLastRunLabel(String(now / 1000 - 3 * 86400), now), 'Last run: 3d ago');
  assert.ok(parseLastRunMs('1730000000')! > 0);
});

test('DEFAULT_ACCOUNT_SORT_KEY is date added newest first', () => {
  assert.equal(DEFAULT_ACCOUNT_SORT_KEY, 'creation_desc');
});

test('sortManageAccounts by name, creation, and last run', () => {
  const rows = [
    { user: 'zeta', created_at: '2026-01-01', last_run: '100' },
    { user: 'alpha', created_at: '2026-06-01', last_run: '300' },
    { user: 'mid', created_at: '2026-03-01', last_run: null },
  ];
  assert.deepEqual(
    sortManageAccounts(rows, 'name_asc').map((r) => r.user),
    ['alpha', 'mid', 'zeta']
  );
  assert.deepEqual(
    sortManageAccounts(rows, DEFAULT_ACCOUNT_SORT_KEY).map((r) => r.user),
    ['alpha', 'mid', 'zeta']
  );
  assert.deepEqual(
    sortManageAccounts(rows, 'creation_desc').map((r) => r.user),
    ['alpha', 'mid', 'zeta']
  );
  assert.deepEqual(
    sortManageAccounts(rows, 'creation_asc').map((r) => r.user),
    ['zeta', 'mid', 'alpha']
  );
  assert.deepEqual(
    sortManageAccounts(rows, 'lastrun_desc').map((r) => r.user),
    ['alpha', 'zeta', 'mid']
  );
});
