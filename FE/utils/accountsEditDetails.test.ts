// Run: npm test
// Edit details from the Manage Accounts … menu (owner 2026-12-12).
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const rowSrc = readFileSync(
  join(here, '../components/Admin/ManageAccountsRow.tsx'),
  'utf8'
);
const accountsPageSrc = readFileSync(
  join(here, '../pages/admin/accounts/index.tsx'),
  'utf8'
);
const sidebarSrc = readFileSync(
  join(here, '../components/Admin/AdminSideBar.tsx'),
  'utf8'
);
const detailsPagePath = join(here, '../pages/admin/details/index.tsx');
const editorPath = join(here, '../components/Admin/AccountDetailsEditor.tsx');

function menuBlock(src: string): string {
  const start = src.indexOf('role="menu"');
  const end = src.indexOf(') : null}', start);
  assert.ok(start >= 0 && end > start, 'account actions menu block missing');
  return src.slice(start, end);
}

test('account … menu includes Edit details and keeps the other actions', () => {
  const menu = menuBlock(rowSrc);
  assert.match(menu, /Edit details/);
  assert.match(menu, /View on Instagram/);
  assert.match(menu, /Pause tracking/);
  assert.match(menu, /Delete account…/);
});

test('Edit details is a menu action, not a form inside the dropdown', () => {
  const menu = menuBlock(rowSrc);
  assert.match(menu, /Edit details/);
  assert.doesNotMatch(menu, /Add detail/);
  assert.doesNotMatch(menu, /Fallback/);
  assert.doesNotMatch(menu, /Enforce/);
  assert.doesNotMatch(menu, /placeholder="Enter value…"/);
  assert.doesNotMatch(menu, /<select/);
});

test('account row stays handle, last run, Feed, Stories, and …', () => {
  assert.match(rowSrc, /formatLastRunLabel\(account\.last_run\)/);
  assert.match(rowSrc, /label="Feed"/);
  assert.match(rowSrc, /label="Stories"/);
  assert.match(rowSrc, /aria-label="Account actions"/);
  assert.doesNotMatch(rowSrc, /Add detail/);
  assert.doesNotMatch(rowSrc, /placeholder="Enter value…"/);
});

test('Accounts page opens the existing details editor for that account only', () => {
  assert.match(accountsPageSrc, /onEditDetails/);
  assert.match(accountsPageSrc, /detailsTarget/);
  assert.match(accountsPageSrc, /AccountDetailsDialog/);
  assert.doesNotMatch(accountsPageSrc, /filteredAccounts\.map/);
  assert.equal(existsSync(editorPath), true, 'missing shared details editor');
  const editorSrc = readFileSync(editorPath, 'utf8');
  // One account id, not a second full list of every poster.
  assert.match(editorSrc, /readAccountDetails\(account\.id\)/);
});

test('saving an edited detail refreshes the row from either API response shape', () => {
  // PUT /admin/details/ returns the detail object itself (Success without
  // status=True). Reading only res.data.data left the old value on screen
  // until the dialog was reopened (browser check 2026-12-12).
  assert.equal(existsSync(editorPath), true, 'missing shared details editor');
  const editorSrc = readFileSync(editorPath, 'utf8');
  assert.match(editorSrc, /res\.data\?\.data \?\? res\.data/);
  assert.doesNotMatch(editorSrc, /onUpdated\(res\.data\.data\)/);
});

test('phone details list stacks Mode and delete instead of hiding them off-screen', () => {
  assert.equal(existsSync(editorPath), true, 'missing shared details editor');
  const editorSrc = readFileSync(editorPath, 'utf8');
  assert.match(editorSrc, /sm:hidden/);
  assert.match(editorSrc, /hidden sm:/);
  assert.doesNotMatch(editorSrc, /min-w-\[32rem\]/);
  // 2026-12-13: three list-field modes plus Save clipped Overwrite to "Ove"
  // when Mode sat on the same phone row as the actions.
  assert.match(editorSrc, /flex flex-col gap-2/);
  assert.match(editorSrc, /whitespace-nowrap/);
});

test('Edit details dialog uses the opaque admin panel color', () => {
  // slate-900 is not in this site's palette. Using it left the dialog
  // see-through over the account list (browser check 2026-12-12).
  assert.equal(existsSync(editorPath), true, 'missing shared details editor');
  const editorSrc = readFileSync(editorPath, 'utf8');
  assert.match(editorSrc, /bg-slate-black border border-stone-gray\/40/);
  assert.doesNotMatch(editorSrc, /bg-slate-900 border border-stone-gray\/40/);
});

test('opened editor keeps field, value, Fallback/Add/Overwrite, Save, add, and delete', () => {
  // 2026-12-13: list fields split Enforce into Add and Overwrite. Saved
  // Enforce rows still overwrite; the editor labels that mode Overwrite.
  assert.equal(existsSync(editorPath), true, 'missing shared details editor');
  const editorSrc = readFileSync(editorPath, 'utf8');
  assert.match(editorSrc, /Field/);
  assert.match(editorSrc, /Value/);
  assert.match(editorSrc, /Fallback/);
  assert.match(editorSrc, /Add/);
  assert.match(editorSrc, /Overwrite/);
  assert.match(editorSrc, /Save/);
  assert.match(editorSrc, /Cancel/);
  assert.match(editorSrc, /Add detail/);
  assert.match(editorSrc, /Delete the "/);
  assert.match(editorSrc, /No details configured yet/);
  assert.match(editorSrc, /All fields have been configured for this account/);
  assert.match(editorSrc, /used only when AI extracts nothing/);
  assert.doesNotMatch(editorSrc, /always overwrites the AI value/);
  assert.match(editorSrc, /createAccountDetail/);
  assert.match(editorSrc, /updateAccountDetail/);
  assert.match(editorSrc, /deleteAccountDetail/);
});

test('admin menu drops Details and keeps the other items', () => {
  // Owner 2026-12-12: remove Details from the main admin menu once Edit
  // details works from the account … menu. Leave every other menu item.
  assert.doesNotMatch(
    sidebarSrc,
    /onTabClickedHandler\('details', '\/admin\/details'\)/
  );
  assert.doesNotMatch(sidebarSrc, />\s*Details\s*</);
  // 2026-12-13: sidebar order lives in adminMenu.ts; items stay present.
  assert.match(sidebarSrc, /adminNavItemsForAccess/);
  const menuSrc = readFileSync(join(here, './adminMenu.ts'), 'utf8');
  assert.match(menuSrc, /page: 'accounts'/);
  assert.match(menuSrc, /href: ADMIN_ACCOUNTS_PATH/);
  assert.match(menuSrc, /page: 'events'/);
  assert.match(menuSrc, /href: ADMIN_LANDING_PATH/);
  assert.match(menuSrc, /page: 'users'/);
  assert.match(menuSrc, /href: '\/admin\/users'/);
  assert.match(menuSrc, /page: 'errors'/);
  assert.match(menuSrc, /href: '\/admin\/errors'/);
  assert.match(menuSrc, /page: 'runs'/);
  assert.match(menuSrc, /href: '\/admin\/runs'/);
  assert.match(menuSrc, /page: 'duplicates'/);
  assert.match(menuSrc, /href: '\/admin\/duplicates'/);
  assert.match(menuSrc, /page: 'feedback'/);
  assert.match(menuSrc, /href: '\/admin\/feedback'/);
  assert.match(menuSrc, /page: 'settings'/);
  assert.match(menuSrc, /href: '\/admin\/settings'/);
  assert.match(sidebarSrc, />\s*Logout\s*</);
});
