// 2026-12-19: Share still copies /favorites/?email=&name=. After favorites
// required a login token, a signed-in viewer saw their own list under the
// other person's name, and a signed-out viewer saw an empty page. Share
// links now send signed-out visitors to login, then load the named
// person's list read-only. Own favorites stay editable.

export type FavoritesShareQuery = {
  email: string;
  name: string;
};

export function parseFavoritesShareQuery(
  search: string
): FavoritesShareQuery | null {
  const raw = (search || '').startsWith('?') ? search.slice(1) : search || '';
  const params = new URLSearchParams(raw);
  const email = params.get('email');
  const name = params.get('name');
  if (!email || !name || email === 'null' || name === 'null') return null;
  return { email, name };
}

function favoritesPathname(path: string): string {
  return ((path || '').split('?')[0] || '').replace(/\/+$/, '') || '/';
}

export function isFavoritesSharePath(path: string): boolean {
  const bare = favoritesPathname(path);
  if (bare !== '/favorites' && bare !== '/favorites/es') return false;
  const query = (path || '').includes('?') ? path.slice(path.indexOf('?') + 1) : '';
  return parseFavoritesShareQuery(query) !== null;
}

export function favoritesShareLoginPath(asPath: string): '/login' | '/login/es' {
  const bare = favoritesPathname(asPath);
  if (bare === '/favorites/es' || bare.startsWith('/favorites/es/')) {
    return '/login/es';
  }
  return '/login';
}

export function postLoginFavoritesPath(
  stored: string | null | undefined,
  fallback: string
): string {
  if (stored && isFavoritesSharePath(stored)) return stored;
  return fallback;
}

function emailsMatch(
  left?: string | null,
  right?: string | null
): boolean {
  if (!left || !right) return false;
  return left.trim().toLowerCase() === right.trim().toLowerCase();
}

export function shouldFetchSharedFavorites(
  isUserLoggedIn: boolean,
  shareEmail?: string | null,
  signedInEmail?: string | null
): boolean {
  if (isUserLoggedIn !== true) return false;
  if (!shareEmail) return false;
  return !emailsMatch(shareEmail, signedInEmail);
}

export function shouldTreatFavoritesAsReadOnly(
  shareEmail?: string | null,
  signedInEmail?: string | null
): boolean {
  if (!shareEmail) return false;
  return !emailsMatch(shareEmail, signedInEmail);
}
