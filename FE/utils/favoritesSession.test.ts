// Run: npm test
//
// 2026-12-19: leftover userEmail painted filled hearts after the login
// cookie was gone, while a heart tap still sent the visitor to Log in.
// Favorites now follow the signed-in session. The short login cookie
// stays short; the refresh cookie lasts about 30 days and can restore
// the session quietly.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  USER_ACCESS_COOKIE_DAYS,
  USER_REFRESH_COOKIE_DAYS,
  shouldLoadCityFavorites,
} from './favoritesSession.ts';

const here = dirname(fileURLToPath(import.meta.url));
const eventsSectionSrc = readFileSync(
  join(here, '../components/Dashboard/EventsSection.tsx'),
  'utf8'
);
const eventServiceSrc = readFileSync(
  join(here, '../services/lib/event.tsx'),
  'utf8'
);
const authActionsSrc = readFileSync(join(here, '../store/actions/auth.ts'), 'utf8');
const userServiceSrc = readFileSync(join(here, '../services/lib/user.tsx'), 'utf8');
const authManagerSrc = readFileSync(join(here, '../layout/AuthManager.tsx'), 'utf8');
const favoritesPageSrc = readFileSync(join(here, '../pages/favorites/index.tsx'), 'utf8');
const favoritesEsPageSrc = readFileSync(
  join(here, '../pages/favorites/es/index.tsx'),
  'utf8'
);

test('signed-out visitors do not load city-list favorites', () => {
  assert.equal(shouldLoadCityFavorites(false), false);
  assert.equal(shouldLoadCityFavorites(true), true);
});

test('the city list loads favorites only when the visitor is signed in', () => {
  const start = eventsSectionSrc.indexOf('const fetchFavoritedEvents');
  assert.ok(start >= 0, 'fetchFavoritedEvents missing');
  const end = eventsSectionSrc.indexOf(
    '}, [store.event.justFavorited, store.auth?.isUserLoggedIn]);',
    start
  );
  assert.ok(end > start, 'favorites load effect missing signed-in dependency');
  const block = eventsSectionSrc.slice(start, end);
  assert.match(block, /shouldLoadCityFavorites/);
  assert.match(block, /setFavoritedEvents\(\[\]\)/);
  assert.doesNotMatch(block, /localStorage\.getItem\('userEmail'\)/);
});

test('favorites API calls send the login token and do not need an email', () => {
  assert.match(eventServiceSrc, /Authorization/);
  assert.match(eventServiceSrc, /userToken/);
  const getFn = eventServiceSrc.slice(
    eventServiceSrc.indexOf('function getFavoritedEvents'),
    eventServiceSrc.indexOf('function getSharedFavoritedEvents')
  );
  assert.doesNotMatch(getFn, /params:\s*params/);
});

test('the favorites page loads the signed-in list from the token', () => {
  for (const src of [favoritesPageSrc, favoritesEsPageSrc]) {
    assert.match(src, /shouldLoadCityFavorites|isUserLoggedIn/);
    const fetchAt = src.indexOf('getFavoritedEvents');
    assert.ok(fetchAt >= 0, 'favorites page still loads favorites');
    const around = src.slice(Math.max(0, fetchAt - 250), fetchAt + 120);
    assert.doesNotMatch(around, /email:\s*userEmail/);
  }
});

test('login keeps a short access cookie and stretches refresh to about 30 days', () => {
  assert.equal(USER_ACCESS_COOKIE_DAYS, 1);
  assert.equal(USER_REFRESH_COOKIE_DAYS, 30);
  assert.match(authActionsSrc, /USER_REFRESH_COOKIE_DAYS/);
  assert.match(authActionsSrc, /USER_ACCESS_COOKIE_DAYS/);
  assert.match(userServiceSrc, /USER_REFRESH_COOKIE_DAYS/);
  assert.doesNotMatch(userServiceSrc, /expires:\s*7/);
  // 2026-12-20: admin refresh uses the same 30-day window as city login.
  assert.match(authActionsSrc, /ADMIN_REFRESH_COOKIE_DAYS/);
  assert.doesNotMatch(authActionsSrc, /expires:\s*isAdmin\s*\?\s*7/);
});

test('AuthManager quietly renews the session from the refresh cookie', () => {
  assert.match(authManagerSrc, /userRefreshToken/);
  assert.match(authManagerSrc, /refetchUserToken/);
  // Restore even when the short access cookie is already gone, so a
  // returning visitor stays signed in for the refresh window.
  assert.match(
    authManagerSrc,
    /!isUserLoggedIn[\s\S]{0,400}userRefreshToken|userRefreshToken[\s\S]{0,400}!isUserLoggedIn/
  );
});

test('logout still clears the visitor email, cookies, and signed-in flag', () => {
  assert.match(authActionsSrc, /localStorage\.removeItem\('userEmail'\)/);
  assert.match(authActionsSrc, /Cookies\.remove\('userToken'\)/);
  assert.match(authActionsSrc, /Cookies\.remove\('userRefreshToken'\)/);
  assert.match(authActionsSrc, /USER_LOGOUT/);
});
