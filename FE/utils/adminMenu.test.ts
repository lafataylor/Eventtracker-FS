// Run: npm test
// Owner 2026-12-13: admin menu starts Events, Duplicates, Accounts;
// the rest keep today's relative order. Opening Admin lands on Events
// and Manage Events still restores the last selected city.
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  ADMIN_ACCOUNTS_PATH,
  ADMIN_LANDING_PATH,
  adminNavItemsForAccess,
} from './adminMenu.ts';

const here = dirname(fileURLToPath(import.meta.url));
const sidebarSrc = readFileSync(
  join(here, '../components/Admin/AdminSideBar.tsx'),
  'utf8'
);
const landingSrc = readFileSync(join(here, '../pages/admin/index.tsx'), 'utf8');
const accountsPagePath = join(here, '../pages/admin/accounts/index.tsx');
const eventsPageSrc = readFileSync(
  join(here, '../pages/admin/events/index.tsx'),
  'utf8'
);
const authManagerSrc = readFileSync(
  join(here, '../layout/AuthManager.tsx'),
  'utf8'
);

test('full admin menu is Events, Duplicates, Accounts, then the previous rest', () => {
  assert.deepEqual(
    adminNavItemsForAccess(true).map((item) => item.label),
    [
      'Events',
      'Duplicates',
      'Accounts',
      'Users',
      'Errors',
      'Runs',
      'Feedback',
      'Settings',
    ]
  );
});

test('venue admin menu is Events, Duplicates, then Errors', () => {
  assert.deepEqual(
    adminNavItemsForAccess(false).map((item) => item.label),
    ['Events', 'Duplicates', 'Errors']
  );
});

test('Accounts lives at /admin/accounts and Admin landing is Events', () => {
  assert.equal(ADMIN_ACCOUNTS_PATH, '/admin/accounts');
  assert.equal(ADMIN_LANDING_PATH, '/admin/events');
  const accounts = adminNavItemsForAccess(true).find(
    (item) => item.page === 'accounts'
  );
  assert.equal(accounts?.href, ADMIN_ACCOUNTS_PATH);
  const events = adminNavItemsForAccess(true).find(
    (item) => item.page === 'events'
  );
  assert.equal(events?.href, ADMIN_LANDING_PATH);
});

test('sidebar renders the shared menu list and keeps Errors badge + Logout', () => {
  assert.match(sidebarSrc, /adminNavItemsForAccess/);
  assert.match(sidebarSrc, /IoIosInformationCircle/);
  assert.match(sidebarSrc, />\s*Logout\s*</);
  assert.doesNotMatch(
    sidebarSrc,
    /onTabClickedHandler\('accounts', '\/admin'\)/
  );
});

test('/admin opens Events and Manage Accounts moved off the landing page', () => {
  assert.match(landingSrc, /ADMIN_LANDING_PATH/);
  assert.match(landingSrc, /router\.(replace|push)\(/);
  assert.doesNotMatch(landingSrc, /currentPage="accounts"/);
  assert.doesNotMatch(landingSrc, /readAdminAccounts/);
  assert.equal(
    existsSync(accountsPagePath),
    true,
    'Manage Accounts should live at pages/admin/accounts/index.tsx'
  );
  const accountsSrc = readFileSync(accountsPagePath, 'utf8');
  assert.match(accountsSrc, /Manage Accounts/);
  assert.match(accountsSrc, /currentPage="accounts"/);
});

test('admin login still enters /admin, which now lands on Events', () => {
  assert.match(authManagerSrc, /router\.push\('\/admin'\)/);
});

test('Manage Events still restores the last selected city on open', () => {
  assert.match(eventsPageSrc, /readRememberedAdminEventsCity/);
  assert.match(eventsPageSrc, /writeRememberedAdminEventsCity/);
  assert.match(eventsPageSrc, /currentPage="events"/);
});

test('other admin pages stay reachable from their routes', () => {
  for (const rel of [
    '../pages/admin/duplicates/index.tsx',
    '../pages/admin/users/index.tsx',
    '../pages/admin/errors/index.tsx',
    '../pages/admin/runs/index.tsx',
    '../pages/admin/feedback/index.tsx',
    '../pages/admin/settings/index.tsx',
    '../pages/admin/details/index.tsx',
  ]) {
    assert.equal(existsSync(join(here, rel)), true, `missing ${rel}`);
  }
});
