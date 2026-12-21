// Run: npm test
//
// 2026-12-20: the owner asked for one connected login. City-page login as
// an admin starts both sessions. Admin login also starts the city-page
// visitor session. While the city login lasts, city pages renew the admin
// session for the same 30 days. Signing out of one signs out of the other.
// Radar stays hidden for regular accounts and signed-out visitors.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  ADMIN_REFRESH_COOKIE_DAYS,
  adminLoginStartsVisitorSession,
  cityPageRenewsAdminSession,
  logoutClearsBothSessions,
  usertypeStartsAdminSessionOnCityLogin,
} from './cityLoginAdminSession.ts';
import {
  USER_REFRESH_COOKIE_DAYS,
} from './favoritesSession.ts';

const here = dirname(fileURLToPath(import.meta.url));
const authActionsSrc = readFileSync(join(here, '../store/actions/auth.ts'), 'utf8');
const authManagerSrc = readFileSync(join(here, '../layout/AuthManager.tsx'), 'utf8');
const adminServiceSrc = readFileSync(join(here, '../services/lib/admin.tsx'), 'utf8');
const userServiceSrc = readFileSync(join(here, '../services/lib/user.tsx'), 'utf8');
const viewModeToggleSrc = readFileSync(
  join(here, '../components/Dashboard/ViewModeToggle.tsx'),
  'utf8'
);
const viewModeSrc = readFileSync(join(here, './viewMode.ts'), 'utf8');

test('city-page login as an admin account still starts the admin session', () => {
  assert.equal(usertypeStartsAdminSessionOnCityLogin('admin'), true);
  assert.equal(usertypeStartsAdminSessionOnCityLogin('regular'), false);
});

test('admin login also starts the city-page visitor session', () => {
  assert.equal(adminLoginStartsVisitorSession(), true);
});

test('signing out of either door signs out of the other', () => {
  assert.equal(logoutClearsBothSessions(), true);
});

test('city pages renew the admin session while the visitor session lasts', () => {
  assert.equal(cityPageRenewsAdminSession(true, 'admin'), true);
  assert.equal(cityPageRenewsAdminSession(true, 'regular'), false);
  assert.equal(cityPageRenewsAdminSession(false, 'admin'), false);
  assert.equal(cityPageRenewsAdminSession(true, undefined), false);
});

test('admin refresh lasts the same 30 days as the city login', () => {
  assert.equal(USER_REFRESH_COOKIE_DAYS, 30);
  assert.equal(ADMIN_REFRESH_COOKIE_DAYS, USER_REFRESH_COOKIE_DAYS);
});

test('login writes the matching refresh window for admin and visitor cookies', () => {
  assert.match(authActionsSrc, /ADMIN_REFRESH_COOKIE_DAYS/);
  assert.doesNotMatch(authActionsSrc, /expires:\s*isAdmin\s*\?\s*7/);
  assert.match(authActionsSrc, /adminLoginStartsVisitorSession/);
  assert.match(authActionsSrc, /setTokenCookies\(tokenRes,\s*false\)/);
  assert.match(authActionsSrc, /USER_LOGIN_SUCCESS/);
});

test('logout always clears both cookie sets and both signed-in flags', () => {
  assert.match(authActionsSrc, /logoutClearsBothSessions/);
  assert.match(authActionsSrc, /Cookies\.remove\('adminToken'\)/);
  assert.match(authActionsSrc, /Cookies\.remove\('userToken'\)/);
  assert.match(authActionsSrc, /USER_LOGOUT/);
  assert.match(authActionsSrc, /LOGOUT/);
  assert.doesNotMatch(
    authActionsSrc,
    /cityPageLogoutClearsAdminSession/
  );
});

test('regular city login still does not start an admin session', () => {
  assert.equal(usertypeStartsAdminSessionOnCityLogin('regular'), false);
  assert.equal(cityPageRenewsAdminSession(true, 'regular'), false);
  const loginStart = authActionsSrc.indexOf('export const login');
  const loginEnd = authActionsSrc.indexOf('export const register');
  assert.ok(loginStart >= 0 && loginEnd > loginStart, 'login() missing');
  const loginSrc = authActionsSrc.slice(loginStart, loginEnd);
  assert.match(loginSrc, /usertypeStartsAdminSessionOnCityLogin/);
  assert.match(loginSrc, /clearAdminSessionCookies/);
  // Visitor refresh must not mint admin cookies for a regular account.
  assert.doesNotMatch(userServiceSrc, /Cookies\.set\('adminToken'/);
  assert.doesNotMatch(userServiceSrc, /Cookies\.set\('adminRefreshToken'/);
});

test('city pages renew admin cookies for the city-login window', () => {
  assert.match(authManagerSrc, /adminRefreshToken/);
  assert.match(authManagerSrc, /refetchToken|renewAdminSession/);
  assert.match(authManagerSrc, /cityPageRenewsAdminSession|usertypeStartsAdminSessionOnCityLogin/);
  // Restore the admin session on city pages, not only on /admin.
  const cityBranch = authManagerSrc.slice(authManagerSrc.indexOf('For other (non-admin) pages'));
  assert.ok(cityBranch.length > 0, 'city-page auth branch missing');
  assert.match(cityBranch, /adminRefreshToken/);
});

test('admin token refresh keeps the 30-day admin refresh cookie', () => {
  assert.match(adminServiceSrc, /ADMIN_REFRESH_COOKIE_DAYS/);
  assert.match(adminServiceSrc, /adminTokenExpiry/);
  assert.doesNotMatch(
    adminServiceSrc,
    /Cookies\.set\('adminRefreshToken',\s*newRefreshToken,\s*\{\s*expires:\s*1\s*\}\)/
  );
});

test('visitor token refresh still lasts about 30 days', () => {
  assert.match(userServiceSrc, /USER_REFRESH_COOKIE_DAYS/);
});

test('Radar stays hidden unless the admin session flag is on', () => {
  assert.match(viewModeSrc, /ADMIN_ONLY_VIEW_MODES: readonly ViewMode\[] = \['radar'\]/);
  assert.match(viewModeSrc, /if \(allowAdminMapViews\) return order/);
  assert.match(viewModeSrc, /return order\.filter\(\(mode\) => !isAdminOnlyViewMode\(mode\)\)/);
  assert.match(viewModeToggleSrc, /allowAdminMapViews = !!store\.auth\?\.isAdminLoggedIn/);
});
