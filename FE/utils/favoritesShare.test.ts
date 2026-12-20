// Run: npm test
//
// 2026-12-19: after favorites required a login token, Share still copied
// /favorites/?email=&name=. A signed-in viewer saw their own list under
// the other person's name. A signed-out viewer saw the name and an empty
// page. Share links now send signed-out visitors to login, then show the
// shared list read-only. Own favorites stay editable.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  favoritesShareLoginPath,
  isFavoritesSharePath,
  parseFavoritesShareQuery,
  postLoginFavoritesPath,
  shouldFetchSharedFavorites,
  shouldTreatFavoritesAsReadOnly,
} from './favoritesShare.ts';

const here = dirname(fileURLToPath(import.meta.url));
const eventServiceSrc = readFileSync(
  join(here, '../services/lib/event.tsx'),
  'utf8'
);
const authManagerSrc = readFileSync(
  join(here, '../layout/AuthManager.tsx'),
  'utf8'
);
const favoritesPageSrc = readFileSync(
  join(here, '../pages/favorites/index.tsx'),
  'utf8'
);
const favoritesEsPageSrc = readFileSync(
  join(here, '../pages/favorites/es/index.tsx'),
  'utf8'
);
const eventsSectionSrc = readFileSync(
  join(here, '../components/Dashboard/EventsSection.tsx'),
  'utf8'
);
const eventCardSrc = readFileSync(
  join(here, '../components/Dashboard/EventCard.tsx'),
  'utf8'
);
const eventDetailsSrc = readFileSync(
  join(here, '../components/Dashboard/EventDetails.tsx'),
  'utf8'
);

test('share query keeps the copied email and name', () => {
  assert.deepEqual(
    parseFavoritesShareQuery('email=dan@test.dev&name=Dan'),
    { email: 'dan@test.dev', name: 'Dan' }
  );
  assert.deepEqual(
    parseFavoritesShareQuery('?email=dan%40test.dev&name=Dan'),
    { email: 'dan@test.dev', name: 'Dan' }
  );
  assert.equal(parseFavoritesShareQuery(''), null);
  assert.equal(parseFavoritesShareQuery('email=dan@test.dev'), null);
  assert.equal(parseFavoritesShareQuery('email=null&name=null'), null);
});

test('a share path is a favorites URL with both email and name', () => {
  assert.equal(
    isFavoritesSharePath('/favorites/?email=dan@test.dev&name=Dan'),
    true
  );
  assert.equal(
    isFavoritesSharePath('/favorites/es/?email=dan@test.dev&name=Dan'),
    true
  );
  assert.equal(isFavoritesSharePath('/favorites/'), false);
  assert.equal(isFavoritesSharePath('/favorites/es/'), false);
  assert.equal(isFavoritesSharePath('/login'), false);
});

test('signed-out share links go to login in the page language', () => {
  assert.equal(
    favoritesShareLoginPath('/favorites/?email=dan@test.dev&name=Dan'),
    '/login'
  );
  assert.equal(
    favoritesShareLoginPath('/favorites/es/?email=dan@test.dev&name=Dan'),
    '/login/es'
  );
});

test('after login a stored share link returns to that shared list', () => {
  assert.equal(
    postLoginFavoritesPath(
      '/favorites/?email=dan@test.dev&name=Dan',
      '/mexicocity/'
    ),
    '/favorites/?email=dan@test.dev&name=Dan'
  );
  assert.equal(
    postLoginFavoritesPath(
      '/favorites/es/?email=dan@test.dev&name=Dan',
      '/es/mexicocity/'
    ),
    '/favorites/es/?email=dan@test.dev&name=Dan'
  );
  assert.equal(postLoginFavoritesPath('/losangeles/', '/mexicocity/'), '/mexicocity/');
  assert.equal(postLoginFavoritesPath(null, '/mexicocity/'), '/mexicocity/');
});

test('a signed-in viewer of someone else fetches that shared list', () => {
  assert.equal(
    shouldFetchSharedFavorites(true, 'dan@test.dev', 'sarah@test.dev'),
    true
  );
  assert.equal(
    shouldFetchSharedFavorites(true, 'sarah@test.dev', 'sarah@test.dev'),
    false
  );
  assert.equal(
    shouldFetchSharedFavorites(false, 'dan@test.dev', null),
    false
  );
  assert.equal(shouldFetchSharedFavorites(true, null, 'sarah@test.dev'), false);
});

test('someone else\'s share is read-only; own favorites stay editable', () => {
  assert.equal(
    shouldTreatFavoritesAsReadOnly('dan@test.dev', 'sarah@test.dev'),
    true
  );
  assert.equal(
    shouldTreatFavoritesAsReadOnly('sarah@test.dev', 'SARAH@test.dev'),
    false
  );
  assert.equal(shouldTreatFavoritesAsReadOnly(null, 'sarah@test.dev'), false);
});

test('the shared favorites API call sends the login token and the share email', () => {
  assert.match(eventServiceSrc, /function getSharedFavoritedEvents/);
  const getFn = eventServiceSrc.slice(
    eventServiceSrc.indexOf('function getSharedFavoritedEvents'),
    eventServiceSrc.indexOf('function addFavoriteEvent')
  );
  assert.match(getFn, /event\/favorites\/shared\//);
  assert.match(getFn, /favoritesAuthHeaders/);
  assert.match(getFn, /email/);
});

test('AuthManager sends a signed-out share visitor to login and returns after sign-in', () => {
  assert.doesNotMatch(
    authManagerSrc,
    /hasEmailParam && hasNameParam[\s\S]{0,80}Allow access regardless of login/
  );
  assert.match(authManagerSrc, /favoritesShareLoginPath|\/login/);
  assert.match(authManagerSrc, /postLoginFavoritesPath/);
  assert.match(authManagerSrc, /AUTH_RETURN_STORAGE_KEY/);
});

test('favorites pages load the shared list when the share email is someone else', () => {
  for (const src of [favoritesPageSrc, favoritesEsPageSrc]) {
    assert.match(src, /shouldFetchSharedFavorites|getSharedFavoritedEvents/);
    assert.match(src, /getSharedFavoritedEvents/);
    assert.match(src, /getFavoritedEvents/);
    assert.match(src, /shouldTreatFavoritesAsReadOnly|readOnlyFavorites|isOtherUser/);
  }
});

test('a shared favorites view cannot toggle hearts', () => {
  assert.match(eventsSectionSrc, /hideFavorite|favoritesReadOnly|readOnlyFavorites/);
  assert.match(eventCardSrc, /hideFavorite/);
  // Desktop favorites open in masonry; that heart used to ignore hideFavorite.
  assert.match(eventCardSrc, /isInMasonryView && !hideFavorite/);
  assert.match(eventDetailsSrc, /hideFavorite|readOnlyFavorites|favoritesReadOnly/);
});

test('Share still copies the existing favorites link format', () => {
  assert.match(
    eventsSectionSrc,
    /https:\/\/lafaslist\.com\/favorites\/\?email=\$\{userEmail\}&name=\$\{userFirstName\}/
  );
});
