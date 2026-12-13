// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  signedInLandingPath,
  canonicalDefaultCitySlug,
} from './defaultCity.ts';

const here = dirname(fileURLToPath(import.meta.url));
const authManagerSrc = readFileSync(
  join(here, '../layout/AuthManager.tsx'),
  'utf8'
);
const userDropdownSrc = readFileSync(
  join(here, '../components/Dashboard/UserDropdown.tsx'),
  'utf8'
);
const authScreenSrc = readFileSync(
  join(here, '../components/Auth/AuthScreen.tsx'),
  'utf8'
);
const locationDropdownSrc = readFileSync(
  join(here, '../components/Dashboard/LocationDropdown.tsx'),
  'utf8'
);
const cityPageSrc = readFileSync(
  join(here, '../pages/[location-name]/index.tsx'),
  'utf8'
);
const authActionSrc = readFileSync(
  join(here, '../store/actions/auth.ts'),
  'utf8'
);
const middlewareSrc = readFileSync(join(here, '../middleware.ts'), 'utf8');

test('signedInLandingPath opens the saved default city after login', () => {
  assert.equal(signedInLandingPath('en', 'losangeles'), '/losangeles/');
  assert.equal(signedInLandingPath('en', 'Los Angeles'), '/losangeles/');
  assert.equal(signedInLandingPath('es', 'berlin'), '/es/berlin/');
});

test('signedInLandingPath keeps Mexico City when no default is set', () => {
  assert.equal(signedInLandingPath('en', null), '/mexicocity/');
  assert.equal(signedInLandingPath('en', ''), '/mexicocity/');
  assert.equal(signedInLandingPath('es', undefined), '/es/mexicocity/');
});

test('canonicalDefaultCitySlug accepts served names and slugs only', () => {
  const served = [
    { name: 'Mexico City', slug: 'mexicocity' },
    { name: 'Los Angeles', slug: 'losangeles' },
    { name: 'Berlin', slug: 'berlin' },
    { name: 'Bali', slug: 'bali' },
  ];
  assert.equal(canonicalDefaultCitySlug('Los Angeles', served), 'losangeles');
  assert.equal(canonicalDefaultCitySlug('losangeles', served), 'losangeles');
  assert.equal(canonicalDefaultCitySlug('Paris', served), null);
  assert.equal(canonicalDefaultCitySlug('', served), null);
  assert.equal(canonicalDefaultCitySlug(null, served), null);
});

test('AuthManager sends a just-logged-in visitor to the default city', () => {
  assert.match(authManagerSrc, /signedInLandingPath/);
  assert.match(authManagerSrc, /readUserDefaultCity/);
  // Login pages still leave for a city; they must not hardcode Mexico City.
  assert.match(authManagerSrc, /path === '\/login\/es'/);
  assert.match(authManagerSrc, /path\.includes\('login'\)/);
  assert.doesNotMatch(
    authManagerSrc,
    /router\.push\(cityPath\(DEFAULT_CITY_NAME/
  );
});

test('login pages keep the wordmark going to Mexico City for signed-out visitors', () => {
  // 2026-12-13: public login/signup share AuthScreen; the wordmark still
  // opens the default city for people who typed the login URL.
  assert.match(authScreenSrc, /cityPath\(DEFAULT_CITY_NAME, language === 'es' \? 'es' : undefined\)/);
  assert.match(authScreenSrc, /language === 'es' \? 'es' : undefined/);
});

test('UserDropdown Home uses the saved default city; cities are not listed in the menu', () => {
  // 2026-12-11: owner moved Default city off the hamburger onto Account
  // and Settings so the signed-in menu matches the account-menu screenshot.
  assert.match(userDropdownSrc, /signedInLandingPath/);
  assert.doesNotMatch(userDropdownSrc, /Default city/);
  assert.doesNotMatch(userDropdownSrc, /Ciudad predeterminada/);
  assert.doesNotMatch(userDropdownSrc, /setUserDefaultCity/);
  assert.doesNotMatch(userDropdownSrc, /servedCities/);
});

test('login stores defaultCity from the API; logout does not need a reducer change', () => {
  assert.match(authActionSrc, /defaultCity/);
  assert.match(authActionSrc, /rememberUserDefaultCity/);
});

test('browsing another city does not write the saved default', () => {
  assert.doesNotMatch(locationDropdownSrc, /setUserDefaultCity/);
  assert.doesNotMatch(locationDropdownSrc, /rememberUserDefaultCity/);
  assert.doesNotMatch(cityPageSrc, /setUserDefaultCity/);
  assert.doesNotMatch(cityPageSrc, /rememberUserDefaultCity/);
});

test('root / lastCity landing for signed-out visitors is unchanged', () => {
  assert.match(middlewareSrc, /LAST_CITY_STORAGE_KEY/);
  assert.match(middlewareSrc, /rootRedirectPath/);
  assert.doesNotMatch(middlewareSrc, /userDefaultCity/);
  assert.doesNotMatch(middlewareSrc, /signedInLandingPath/);
});
