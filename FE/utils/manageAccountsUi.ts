// Manage Accounts helpers (redesign LAF-104, 2026-11-29).
// City memory, username parse/validate, filters, Last Run labels.
// Keep layout helpers used by older AccountsSection/ListItem surfaces.

export const ALL_CITIES = 'all';
export const MANAGE_ACCOUNTS_CITY_KEY = 'manageAccountsSelectedCity';

/** Sentinel value for the Manage Accounts "New city…" row. */
export const NEW_CITY_OPTION = '__new_city__';

/** Known programme cities always offered in the city dropdown. */
export const KNOWN_MANAGE_CITIES = [
  'Los Angeles',
  'Mexico City',
  'Berlin',
  'Bali',
] as const;

export type AccountFilterKind = 'all' | 'feed' | 'stories' | 'paused';

export type ManageAccountLike = {
  user?: string | null;
  forLocation?: string | null;
  status?: string | null;
  track_feed?: boolean | null;
  track_stories?: boolean | null;
  created_at?: string;
  last_run?: string | null;
};

export type CityOption = {
  value: string;
  label: string;
  count: number;
};

type StorageLike = {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem?(key: string): void;
};

/**
 * Props for the Add-accounts IG handle field so browsers (especially Mobile
 * Safari / iCloud Keychain) do not treat it as a site login username field.
 * Still a normal text entry for Instagram handles — only the autofill
 * heuristics change. Prefer type=search + a non-login name; autocomplete=off
 * alone is often ignored on iOS.
 */
export function igHandleInputAutofillProps(id: string = 'ig-handle'): {
  type: 'search';
  name: string;
  id: string;
  autoComplete: 'off';
  autoCorrect: 'off';
  autoCapitalize: 'off';
  spellCheck: false;
  inputMode: 'search';
} {
  return {
    type: 'search',
    name: 'ig-handle',
    id,
    autoComplete: 'off',
    autoCorrect: 'off',
    autoCapitalize: 'off',
    spellCheck: false,
    inputMode: 'search',
  };
}

/** Strip leading @ and lowercase; empty string when nothing left. */
export function normalizeUsername(raw: string): string {
  return raw.trim().replace(/^@+/g, '').toLowerCase();
}

/**
 * Instagram handle rules we enforce before POST: 1–30 chars of letters,
 * digits, underscore, period; no leading/trailing/double period.
 */
export function isValidInstagramUsername(raw: string): boolean {
  const u = normalizeUsername(raw);
  if (!u || u.length > 30) return false;
  if (!/^[a-z0-9._]+$/.test(u)) return false;
  if (u.startsWith('.') || u.endsWith('.') || u.includes('..')) return false;
  return true;
}

/**
 * Split a typed or pasted blob into candidate handles. Order preserved;
 * duplicates within the blob are dropped (first wins). Invalid tokens go
 * to `invalid` so the UI can warn without posting them.
 */
export function parseAccountUsernames(input: string): {
  valid: string[];
  invalid: string[];
} {
  const parts = input
    .split(/[\s,;]+/)
    .map((p) => p.trim())
    .filter((p) => p.length > 0);

  const valid: string[] = [];
  const invalid: string[] = [];
  const seen = new Set<string>();

  for (const part of parts) {
    const normalized = normalizeUsername(part);
    if (!normalized) continue;
    if (!isValidInstagramUsername(normalized)) {
      if (!invalid.includes(normalized)) invalid.push(normalized);
      continue;
    }
    if (seen.has(normalized)) continue;
    seen.add(normalized);
    valid.push(normalized);
  }

  return { valid, invalid };
}

/**
 * Parse a CSV/txt import body the way the old AddAccount panel did: free
 * text of handles separated by commas, whitespace, or newlines. Validation
 * matches Manage Accounts paste-add (report invalid; do not POST them).
 */
export function parseAccountsFromImportFile(text: string): {
  valid: string[];
  invalid: string[];
} {
  return parseAccountUsernames(text ?? '');
}

/**
 * Normalize an Apify following-list payload into the same valid/invalid
 * shape as paste and CSV import.
 */
export function parseAccountsFromFollowingList(
  accounts: readonly string[] | null | undefined
): {
  valid: string[];
  invalid: string[];
} {
  if (!accounts || accounts.length === 0) {
    return { valid: [], invalid: [] };
  }
  return parseAccountUsernames(accounts.join(','));
}

export function readRememberedCity(
  storage?: StorageLike | null,
  fallback: string = ALL_CITIES
): string {
  if (!storage) return fallback;
  try {
    const raw = storage.getItem(MANAGE_ACCOUNTS_CITY_KEY);
    if (!raw || !raw.trim()) return fallback;
    return raw.trim();
  } catch {
    return fallback;
  }
}

export function writeRememberedCity(
  city: string,
  storage?: StorageLike | null
): void {
  if (!storage) return;
  try {
    if (!city || city === ALL_CITIES) {
      storage.setItem(MANAGE_ACCOUNTS_CITY_KEY, ALL_CITIES);
      return;
    }
    storage.setItem(MANAGE_ACCOUNTS_CITY_KEY, city);
  } catch {
    // localStorage can throw in private mode — ignore.
  }
}

/** Adding requires a concrete city; All Cities is filter-only. */
export function canAddWithSelectedCity(selectedCity: string): boolean {
  return Boolean(selectedCity) && selectedCity !== ALL_CITIES;
}

/**
 * Edit aliases is available for a concrete metro (not All cities / New city…
 * / the empty "general" bucket).
 */
export function canEditSelectedCityAliases(selectedCity: string): boolean {
  return (
    Boolean(selectedCity) &&
    selectedCity !== ALL_CITIES &&
    selectedCity !== NEW_CITY_OPTION &&
    selectedCity !== 'general'
  );
}

export type EditableCityRowLike = {
  id?: number | null;
  name?: string | null;
  center_lat?: number | null;
  center_lng?: number | null;
  coverage_radius_miles?: number | null;
  out_of_region_miles?: number | null;
  aliases?: string[] | null;
};

/** Match a registry row by name (case-insensitive) for Edit aliases…. */
export function findEditableCityRow<T extends EditableCityRowLike>(
  rows: readonly T[],
  cityName: string
): T | null {
  const key = (cityName || '').trim().toLowerCase();
  if (!key) return null;
  return (
    rows.find((row) => (row.name || '').trim().toLowerCase() === key) || null
  );
}

export function accountCity(account: ManageAccountLike): string {
  const loc = (account.forLocation || '').trim();
  return loc || 'general';
}

export function trackFeedOn(account: ManageAccountLike): boolean {
  // null / undefined → feed on (historical default)
  return account.track_feed !== false;
}

export function trackStoriesOn(account: ManageAccountLike): boolean {
  // null / undefined → stories off
  return account.track_stories === true;
}

/**
 * Paused = status away from Tracking, or both scrape paths off
 * (the UI "pause tracking" action turns both flags off).
 */
export function isAccountPaused(account: ManageAccountLike): boolean {
  const status = (account.status || 'Tracking').trim();
  if (status !== 'Tracking') return true;
  return !trackFeedOn(account) && !trackStoriesOn(account);
}

export function filterAccountsByCity<T extends ManageAccountLike>(
  accounts: T[],
  city: string
): T[] {
  if (!city || city === ALL_CITIES) return accounts.slice();
  return accounts.filter((a) => accountCity(a) === city);
}

export function filterAccountsByKind<T extends ManageAccountLike>(
  accounts: T[],
  kind: AccountFilterKind
): T[] {
  if (kind === 'all') return accounts.slice();
  if (kind === 'feed') return accounts.filter((a) => trackFeedOn(a));
  if (kind === 'stories') return accounts.filter((a) => trackStoriesOn(a));
  if (kind === 'paused') return accounts.filter((a) => isAccountPaused(a));
  return accounts.slice();
}

export function filterAccountsBySearch<T extends ManageAccountLike>(
  accounts: T[],
  query: string
): T[] {
  const q = query.trim().toLowerCase().replace(/^@+/, '');
  if (!q) return accounts.slice();
  return accounts.filter((a) => (a.user || '').toLowerCase().includes(q));
}

export function buildCityOptions(
  accounts: ManageAccountLike[],
  knownCities: readonly string[] = KNOWN_MANAGE_CITIES
): CityOption[] {
  const counts = new Map<string, number>();
  for (const account of accounts) {
    const city = accountCity(account);
    counts.set(city, (counts.get(city) || 0) + 1);
  }

  for (const known of knownCities) {
    if (!counts.has(known)) counts.set(known, 0);
  }

  const cities = Array.from(counts.keys())
    .filter((c) => c !== 'general')
    .sort((a, b) => a.localeCompare(b));

  // Keep "general" at the end if any accounts lack a location.
  if (counts.has('general')) {
    cities.push('general');
  }

  const options: CityOption[] = [
    { value: ALL_CITIES, label: 'All cities', count: accounts.length },
  ];
  for (const city of cities) {
    options.push({
      value: city,
      label: city === 'general' ? 'No location' : city,
      count: counts.get(city) || 0,
    });
  }
  options.push({
    value: NEW_CITY_OPTION,
    label: 'New city…',
    count: 0,
  });
  return options;
}

export type AccountSortKey =
  | 'name_asc'
  | 'name_desc'
  | 'creation_asc'
  | 'creation_desc'
  | 'lastrun_desc'
  | 'lastrun_asc';

/** Manage Accounts list default: newest added first (LAF-110, 2026-11-30). */
export const DEFAULT_ACCOUNT_SORT_KEY: AccountSortKey = 'creation_desc';

export function sortManageAccounts<T extends ManageAccountLike>(
  accounts: T[],
  sortKey: AccountSortKey
): T[] {
  const sorted = accounts.slice();
  const lastRunMs = (a: ManageAccountLike) => {
    const n = parseLastRunMs(a.last_run);
    return n == null ? -1 : n;
  };

  sorted.sort((a, b) => {
    if (sortKey === 'name_asc' || sortKey === 'name_desc') {
      const cmp = (a.user || '')
        .toLowerCase()
        .localeCompare((b.user || '').toLowerCase());
      return sortKey === 'name_asc' ? cmp : -cmp;
    }
    if (sortKey === 'creation_asc' || sortKey === 'creation_desc') {
      const ta = new Date(a.created_at || 0).getTime();
      const tb = new Date(b.created_at || 0).getTime();
      return sortKey === 'creation_asc' ? ta - tb : tb - ta;
    }
    if (sortKey === 'lastrun_asc' || sortKey === 'lastrun_desc') {
      const ta = lastRunMs(a);
      const tb = lastRunMs(b);
      return sortKey === 'lastrun_asc' ? ta - tb : tb - ta;
    }
    return 0;
  });
  return sorted;
}

/** Unix-seconds string (or number-like) → ms, else null. */
export function parseLastRunMs(
  lastRun: string | number | null | undefined
): number | null {
  if (lastRun == null || lastRun === '') return null;
  const n = typeof lastRun === 'number' ? lastRun : Number(lastRun);
  if (!Number.isFinite(n) || n <= 0) return null;
  // Values under 1e12 are seconds (scraper writes timezone.now().timestamp()).
  return n < 1e12 ? n * 1000 : n;
}

/**
 * Relative "Last run: 2h ago" label. Uses America/Los_Angeles wall clock only
 * for the absolute fallback when older than a week.
 */
export function formatLastRunLabel(
  lastRun: string | number | null | undefined,
  nowMs: number = Date.now()
): string {
  const ms = parseLastRunMs(lastRun);
  if (ms == null) return 'Last run: never';

  const diffSec = Math.max(0, Math.floor((nowMs - ms) / 1000));
  if (diffSec < 60) return 'Last run: just now';
  const mins = Math.floor(diffSec / 60);
  if (mins < 60) return `Last run: ${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 48) return `Last run: ${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 14) return `Last run: ${days}d ago`;

  const d = new Date(ms);
  const label = d.toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    timeZone: 'America/Los_Angeles',
  });
  return `Last run: ${label}`;
}

/** True when this handle already has a row for the city. */
export function accountExistsInCity(
  accounts: ManageAccountLike[],
  username: string,
  city: string
): boolean {
  const u = normalizeUsername(username);
  return accounts.some(
    (a) =>
      normalizeUsername(a.user || '') === u && accountCity(a) === city
  );
}

/**
 * Copy for the Manage Accounts success dialog after addUser.
 * CSV / Following List (and paste) auto-save; this is the clear "N added"
 * feedback so a silent file-pick save does not feel surprising
 * (owner 2026-03-04).
 */
export function formatAccountsAddedDialog(
  addedCount: number,
  skippedCount: number,
  city: string
): { title: string; body: string } {
  const title = addedCount === 1 ? '1 added' : `${addedCount} added`;
  let body = `Saved to ${city}.`;
  if (skippedCount > 0) {
    body +=
      skippedCount === 1
        ? ' 1 already existed for this city and was skipped.'
        : ` ${skippedCount} already existed for this city and were skipped.`;
  }
  return { title, body };
}

// --- Legacy layout helpers (AccountsSection / AccountsListItem) ---

/** City / location accordion starts collapsed when Manage Accounts opens. */
export function accountsCitySectionDefaultExpanded(_index: number): boolean {
  return false;
}

/**
 * Whether a row surface still shows the "Tracking" status badge/column.
 * Both mobile and desktop drop it; feed/stories toggles are the controls.
 */
export function accountsRowShowsTrackingStatus(
  surface: 'mobile' | 'desktop'
): boolean {
  void surface;
  return false;
}

/** Mobile: feed/stories sit on the title row (right), not under the Added line. */
export function accountsMobileTrackControlsOnTitleRow(): boolean {
  return true;
}

/** Compact mobile labels — full "Track feed" is too wide beside the handle. */
export function accountsMobileTrackLabel(
  field: 'track_feed' | 'track_stories'
): string {
  return field === 'track_feed' ? 'Feed' : 'Stories';
}

/** Desktop table grid without the Status column. */
export function accountsDesktopTableGridClass(): string {
  return 'grid-cols-[50px_2fr_1fr_1.2fr_1.2fr]';
}
