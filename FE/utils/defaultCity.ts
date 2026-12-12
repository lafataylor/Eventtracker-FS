// Per-user default city after login (LAF-232, 2026-12-11).
// lastCity stays the device's browsing memory. This key is the account
// choice copied from login /auth/me so AuthManager can open a city
// without waiting on another round trip. Browsing a city must not write it.
//
// Slug/path helpers are copied here (same rules as locationSlug.ts) so
// node --test can load this file: TypeScript check forbids a .ts import
// suffix, and Node's ESM loader requires one.

export const USER_DEFAULT_CITY_KEY = 'userDefaultCity';

const DEFAULT_CITY_NAME = 'Mexico City';

export type ServedCityChoice = {
  name: string;
  slug: string;
};

const toLocationSlug = (value?: string | null): string => {
  const folded = (value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
  return folded.replace(/[^a-z0-9]+/g, '');
};

const cityPath = (
  nameOrSlug: string,
  language: 'en' | 'es' = 'en'
): string => {
  const slug = toLocationSlug(nameOrSlug);
  return language === 'es' ? `/es/${slug}` : `/${slug}`;
};

export const canonicalDefaultCitySlug = (
  value?: string | null,
  served: ServedCityChoice[] = []
): string | null => {
  const wanted = toLocationSlug(value);
  if (!wanted) return null;
  if (!served.length) return wanted;
  const match = served.find(
    (row) =>
      toLocationSlug(row.slug) === wanted || toLocationSlug(row.name) === wanted
  );
  return match ? toLocationSlug(match.slug || match.name) : null;
};

export const signedInLandingPath = (
  language: 'en' | 'es' = 'en',
  defaultCity?: string | null
): string => {
  const slug = toLocationSlug(defaultCity);
  return `${cityPath(slug || DEFAULT_CITY_NAME, language)}/`;
};

export const rememberUserDefaultCity = (nameOrSlug?: string | null): void => {
  if (typeof window === 'undefined') return;
  try {
    const slug = toLocationSlug(nameOrSlug);
    if (!slug) {
      window.localStorage.removeItem(USER_DEFAULT_CITY_KEY);
      return;
    }
    window.localStorage.setItem(USER_DEFAULT_CITY_KEY, slug);
  } catch {
    // Private mode / blocked storage — login still works.
  }
};

export const readUserDefaultCity = (): string | null => {
  if (typeof window === 'undefined') return null;
  try {
    return (
      toLocationSlug(window.localStorage.getItem(USER_DEFAULT_CITY_KEY)) || null
    );
  } catch {
    return null;
  }
};

export const clearUserDefaultCity = (): void => {
  rememberUserDefaultCity(null);
};
