// City URLs: lowercase, no spaces, no hyphens.
// "Los Angeles" → /losangeles. Same rule for every city we add later —
// pass the human name through toLocationSlug / cityPath; do not insert dashes.
// 2026-11-14: owner asked to drop the hyphen between city-name words.

const RESERVED_CITY_PATHS = new Set([
  'about',
  'account',
  'admin',
  'api',
  'event',
  'experimental',
  'es',
  'favorites',
  'login',
  'register',
]);

// Titles for the cities we ship today, so /losangeles still reads
// "Los Angeles" before the locations API returns. A new city is titled
// from that API's real name ("New York"), not from this list.
const BUILTIN_CITY_NAMES = [
  'Mexico City',
  'Los Angeles',
  'Berlin',
  'Bali',
];

export const DEFAULT_CITY_NAME = 'Mexico City';

export const toLocationSlug = (value?: string | null): string => {
  // Strip accents so Bogotá and bogota share /bogota (matches API city_slug).
  const folded = (value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
  return folded.replace(/[^a-z0-9]+/g, '');
};

export const locationSlugMatches = (a: string, b: string): boolean =>
  toLocationSlug(a) === toLocationSlug(b);

export const cityPath = (
  nameOrSlug: string,
  language: 'en' | 'es' = 'en'
): string => {
  const slug = toLocationSlug(nameOrSlug);
  return language === 'es' ? `/es/${slug}` : `/${slug}`;
};

// Pull a city slug out of a city page path so Favorites/About can
// remember where the user came from. Reserved site paths never count
// as cities. 2026-12-04: Favorites back chevron was hardcoded to
// Mexico City; exit must restore the city they opened Favorites from.
export const citySlugFromPath = (pathname: string): string | null => {
  const segments = (pathname || '').split('/').filter(Boolean);
  let candidate: string | null = null;

  if (segments.length === 1) {
    candidate = segments[0];
  } else if (segments.length === 2 && segments[0] === 'es') {
    candidate = segments[1];
  }

  if (!candidate || RESERVED_CITY_PATHS.has(candidate.toLowerCase())) {
    return null;
  }
  return toLocationSlug(candidate);
};

// Favorites (and About) exit target: last remembered city, else default.
export const favoritesExitPath = (
  language: 'en' | 'es' = 'en',
  storedCity?: string | null
): string => {
  const slug = toLocationSlug(storedCity);
  return cityPath(slug || DEFAULT_CITY_NAME, language);
};

// Persisted so Favorites/About/share-close can restore the city the user
// was actually browsing. City dropdown and city pages write this; do not
// only set it when opening Favorites (LAF-183: LA home screen → Tokyo
// then detail close must not snap back to LA).
export const LAST_CITY_STORAGE_KEY = 'lastCity';

export const rememberLastCity = (nameOrSlug?: string | null): void => {
  const slug = toLocationSlug(nameOrSlug);
  if (!slug || typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(LAST_CITY_STORAGE_KEY, slug);
    // Cookie so middleware can send "/" (PWA start_url fallback) to the
    // last city instead of hardcoded Mexico City (LAF-184, 2026-12-05).
    document.cookie = `${LAST_CITY_STORAGE_KEY}=${encodeURIComponent(
      slug
    )};path=/;max-age=31536000;samesite=lax`;
  } catch {
    // Private mode / blocked storage — browsing still works.
  }
};

export const readLastCity = (): string | null => {
  if (typeof window === 'undefined') return null;
  try {
    return toLocationSlug(window.localStorage.getItem(LAST_CITY_STORAGE_KEY)) || null;
  } catch {
    return null;
  }
};

export const isSharedEventPage = (pathname: string): boolean =>
  pathname === '/event/share/[id]' || /\/event\/share\/[^/]+/.test(pathname);

// Closing a shared event should land on that event's city, not Mexico City.
// forLocation is the human name from the API ("Los Angeles"); cityPath
// turns it into the dashless URL. A missing/general location still falls
// back to Mexico City. New cities work without extra code.
export const sharedEventCityPath = (
  event: {
    forLocation?: string | null;
    poster?: { forLocation?: string | null } | null;
    viewing_language?: string;
  },
  language: 'en' | 'es' = 'en'
): string => {
  const raw = (event.forLocation || event.poster?.forLocation || '').trim();
  const first = raw.split(',')[0].trim();
  const city =
    !first || first.toLowerCase() === 'general' ? DEFAULT_CITY_NAME : first;
  const lang = event.viewing_language === 'es' ? 'es' : language;
  return cityPath(city, lang);
};

// Prefer the city the user was already browsing (Tokyo after a dropdown
// switch) over the event's account forLocation (often still LA). Used when
// leaving /event/share/:id so close does not undo the city switch.
export const sharedEventClosePath = (
  event: {
    forLocation?: string | null;
    poster?: { forLocation?: string | null } | null;
    viewing_language?: string;
  },
  language: 'en' | 'es' = 'en',
  rememberedCity?: string | null
): string => {
  const remembered = toLocationSlug(rememberedCity);
  if (remembered) {
    const lang = event.viewing_language === 'es' ? 'es' : language;
    return cityPath(remembered, lang);
  }
  return sharedEventCityPath(event, language);
};

export const isMexicoCity = (nameOrSlug?: string | null): boolean =>
  toLocationSlug(nameOrSlug) === 'mexicocity';

export const isSanFrancisco = (nameOrSlug?: string | null): boolean =>
  toLocationSlug(nameOrSlug).includes('sanfran');

export const displayLocationName = (
  slugOrName: string,
  knownNames: string[] = []
): string => {
  if (!slugOrName) return '';
  if (slugOrName === 'general') return 'General';
  const key = toLocationSlug(slugOrName);
  const match = [...BUILTIN_CITY_NAMES, ...knownNames].find(
    (name) => toLocationSlug(name) === key
  );
  const source = match || slugOrName;
  return source
    .replace(/-/g, ' ')
    .split(' ')
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ');
};

// Old /los-angeles bookmarks, and any future hyphenated city URL, rewrite
// to the dashless form. Returns null when the path is already dashless or
// is not a city page.
export const redirectHyphenatedCityPath = (pathname: string): string | null => {
  const match = pathname.match(/^\/(es\/)?([^/]+)(\/?)$/);
  if (!match) return null;
  const prefix = match[1] || '';
  const slug = match[2];
  if (RESERVED_CITY_PATHS.has(slug) || !slug.includes('-')) return null;
  return `/${prefix}${slug.replace(/-/g, '')}/`;
};

// --- PWA / Add to Home Screen (LAF-184 / LAF-209) -----------------------
// Kept in this file (no sibling imports) so node --test can load it.
// #163 set start_url "/"; icons saved from /losangeles/ opened Mexico City.
// Prefer the current city path; "/" falls through middleware → lastCity.
// 2026-12-06: Admin Add to Home Screen also hit "/" (public city) — use
// /admin/ for any /admin… page (LAF-209).

export const WEB_MANIFEST_PATH = '/api/manifest';
export const ADMIN_PWA_START_URL = '/admin/';

/** Path only (no query/hash), with a trailing slash to match trailingSlash. */
export const normalizeAppPath = (raw: string): string => {
  const path = (raw || '/').split('?')[0].split('#')[0] || '/';
  if (path === '/') return '/';
  return path.endsWith('/') ? path : `${path}/`;
};

/** True for /admin and /admin/... (normalized trailing slash). */
export const isAdminAppPath = (asPath: string): boolean => {
  const path = normalizeAppPath(asPath);
  return path === ADMIN_PWA_START_URL || path.startsWith('/admin/');
};

/**
 * City page → that city's path. Admin → /admin/. Anything else → "/" so
 * lastCity / default can decide (Favorites, About, share landings, root).
 */
export const pwaStartUrlFromPath = (asPath: string): string => {
  const path = normalizeAppPath(asPath);
  if (isAdminAppPath(path)) return ADMIN_PWA_START_URL;
  const slug = citySlugFromPath(path);
  if (!slug) return '/';
  const isEs = path === '/es/' || path.startsWith('/es/');
  return `${cityPath(slug, isEs ? 'es' : 'en')}/`;
};

/**
 * Only allow /{city}/, /es/{city}/, /admin/, or root. Rejects absolute
 * URLs, protocol-relative hosts, and other reserved site sections.
 * Admin deep links (events, duplicates, …) canonicalize to /admin/.
 */
export const sanitizeManifestStartUrl = (
  raw?: string | string[] | null
): string => {
  const value = Array.isArray(raw) ? raw[0] : raw;
  if (!value || typeof value !== 'string') return '/';
  let decoded = value;
  try {
    decoded = decodeURIComponent(value);
  } catch {
    return '/';
  }
  const path = normalizeAppPath(decoded.trim());
  if (path === '/') return '/';
  if (!path.startsWith('/') || path.startsWith('//')) return '/';
  if (/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(path)) return '/';

  if (isAdminAppPath(path)) return ADMIN_PWA_START_URL;

  const segments = path.split('/').filter(Boolean);
  if (segments.length === 1) {
    const slug = toLocationSlug(segments[0]);
    if (!slug || RESERVED_CITY_PATHS.has(slug) || slug === 'es') return '/';
    return `/${slug}/`;
  }
  if (segments.length === 2 && segments[0] === 'es') {
    const slug = toLocationSlug(segments[1]);
    if (!slug || RESERVED_CITY_PATHS.has(slug)) return '/';
    return `/es/${slug}/`;
  }
  return '/';
};

export const pwaManifestHref = (asPath: string): string => {
  const start = pwaStartUrlFromPath(asPath);
  if (start === '/') return WEB_MANIFEST_PATH;
  return `${WEB_MANIFEST_PATH}?start=${encodeURIComponent(start)}`;
};

export const buildWebManifest = (startUrl: string) => {
  const start_url = sanitizeManifestStartUrl(startUrl);
  return {
    name: "Lafa's List",
    short_name: "Lafa's List",
    description:
      'Live events in Mexico City, Los Angeles, Berlin, Bali, and more.',
    start_url,
    scope: '/',
    display: 'standalone' as const,
    background_color: '#0B0B0B',
    theme_color: '#0B0B0B',
    icons: [
      {
        src: '/favicon-96x96.png',
        sizes: '96x96',
        type: 'image/png',
        purpose: 'any',
      },
      {
        src: '/favicon.svg',
        sizes: 'any',
        type: 'image/svg+xml',
        purpose: 'any',
      },
    ],
  };
};

/** Root /es landings: remembered city if safe, else Mexico City. */
export const rootRedirectPath = (
  pathname: string,
  storedCity?: string | null
): string => {
  const isEs =
    pathname === '/es' || pathname === '/es/' || pathname.startsWith('/es/');
  const slug = toLocationSlug(storedCity) || toLocationSlug(DEFAULT_CITY_NAME);
  return `${cityPath(slug, isEs ? 'es' : 'en')}/`;
};
