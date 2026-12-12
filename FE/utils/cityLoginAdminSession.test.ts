// Run: npm test
//
// 2026-12-11: signing in on the public city-page login (/login) with an
// admin password used auth/userLogin/ and set only userToken. Radar
// requires adminToken / isAdminLoggedIn, so the owner looked signed in
// and still could not find Radar. These rules keep regular visitor login
// unchanged, start the admin session only for an admin usertype, and
// let city-page logout drop that admin session when this login created it.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  CITY_LOGIN_ADMIN_SESSION_KEY,
  cityPageLogoutClearsAdminSession,
  usertypeStartsAdminSessionOnCityLogin,
} from './cityLoginAdminSession.ts';

test('regular visitor login does not start an admin session', () => {
  assert.equal(usertypeStartsAdminSessionOnCityLogin('regular'), false);
});

test('admin usertype on the city-page login starts an admin session', () => {
  assert.equal(usertypeStartsAdminSessionOnCityLogin('admin'), true);
});

test('a missing or unknown usertype does not start an admin session', () => {
  assert.equal(usertypeStartsAdminSessionOnCityLogin(undefined), false);
  assert.equal(usertypeStartsAdminSessionOnCityLogin(null), false);
  assert.equal(usertypeStartsAdminSessionOnCityLogin(''), false);
  assert.equal(usertypeStartsAdminSessionOnCityLogin('Admin'), false);
  assert.equal(usertypeStartsAdminSessionOnCityLogin('superadmin'), false);
});

test('city-page logout clears the admin session only when city login created it', () => {
  assert.equal(cityPageLogoutClearsAdminSession('1'), true);
  assert.equal(cityPageLogoutClearsAdminSession(null), false);
  assert.equal(cityPageLogoutClearsAdminSession(undefined), false);
  assert.equal(cityPageLogoutClearsAdminSession(''), false);
  assert.equal(cityPageLogoutClearsAdminSession('0'), false);
});

test('the city-login admin-session marker has a stable storage key', () => {
  assert.equal(CITY_LOGIN_ADMIN_SESSION_KEY, 'adminSessionFromCityLogin');
});
