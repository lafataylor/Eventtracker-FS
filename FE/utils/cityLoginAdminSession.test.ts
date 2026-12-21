// Run: npm test
//
// 2026-12-11: signing in on the public city-page login (/login) with an
// admin password used auth/userLogin/ and set only userToken. Radar
// requires adminToken / isAdminLoggedIn, so the owner looked signed in
// and still could not find Radar. These rules keep regular visitor login
// unchanged and start the admin session only for an admin usertype.
// 2026-12-20: signing out of either door now signs out of the other.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  CITY_LOGIN_ADMIN_SESSION_KEY,
  logoutClearsBothSessions,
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

test('signing out of the city page or Admin signs out of both sessions', () => {
  assert.equal(logoutClearsBothSessions(), true);
});

test('the city-login admin-session marker has a stable storage key', () => {
  assert.equal(CITY_LOGIN_ADMIN_SESSION_KEY, 'adminSessionFromCityLogin');
});
