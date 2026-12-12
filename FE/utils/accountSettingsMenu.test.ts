// Run: npm test
// Signed-in city-page menu + Account and Settings (2026-12-11).
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const userDropdownSrc = readFileSync(
  join(here, '../components/Dashboard/UserDropdown.tsx'),
  'utf8'
);
const authManagerSrc = readFileSync(
  join(here, '../layout/AuthManager.tsx'),
  'utf8'
);
const accountPagePath = join(here, '../pages/account/index.tsx');
const accountEsPagePath = join(here, '../pages/account/es/index.tsx');
const locationDropdownSrc = readFileSync(
  join(here, '../components/Dashboard/LocationDropdown.tsx'),
  'utf8'
);

const signedInMenu = (() => {
  const start = userDropdownSrc.indexOf('{isOpen && !isLoggedOut &&');
  const end = userDropdownSrc.indexOf('{isOpen && isLoggedOut &&');
  assert.ok(start >= 0 && end > start, 'signed-in menu block missing');
  return userDropdownSrc.slice(start, end);
})();

test('signed-in hamburger matches the account menu screenshot labels', () => {
  assert.match(signedInMenu, /Account & Settings/);
  assert.match(signedInMenu, /\{language === 'es' \? 'Inicio' : 'Home'\}/);
  assert.match(signedInMenu, /\{language === 'es' \? 'Favoritos' : 'Favorites'\}/);
  assert.match(signedInMenu, /\{language === 'es' \? 'Acerca de' : 'About \/ FAQ'\}/);
  assert.match(
    signedInMenu,
    /\{language === 'es' \? 'Enviar comentarios' : 'Submit Feedback'\}/
  );
  assert.match(signedInMenu, /\{language === 'es' \? 'Cerrar sesión' : 'Logout'\}/);
  assert.match(signedInMenu, /Switch to 🇲🇽 Español/);
});

test('signed-in hamburger shows avatar initials and the display name', () => {
  assert.match(signedInMenu, /initials/);
  assert.match(signedInMenu, /userFirstName/);
  assert.match(signedInMenu, /userLastName/);
});

test('signed-in hamburger opens Account and Settings and lists no cities', () => {
  assert.match(signedInMenu, /\/account/);
  assert.doesNotMatch(signedInMenu, /Mexico City/);
  assert.doesNotMatch(signedInMenu, /Los Angeles/);
  assert.doesNotMatch(signedInMenu, /Berlin/);
  assert.doesNotMatch(signedInMenu, /Bali/);
  assert.doesNotMatch(signedInMenu, /Default city/);
  assert.doesNotMatch(signedInMenu, /Ninguna/);
});

test('Spanish Account and Settings label is present', () => {
  assert.match(signedInMenu, /Cuenta y ajustes/);
});

test('Account and Settings is a real destination with the default-city picker', () => {
  assert.equal(existsSync(accountPagePath), true, 'missing /account page');
  assert.equal(existsSync(accountEsPagePath), true, 'missing /account/es page');
  const en = readFileSync(accountPagePath, 'utf8');
  const es = readFileSync(accountEsPagePath, 'utf8');
  assert.match(en, /AccountSettings/);
  assert.match(es, /AccountSettings/);
  const settingsSrc = readFileSync(
    join(here, '../components/Dashboard/AccountSettings.tsx'),
    'utf8'
  );
  assert.match(settingsSrc, /Default city/);
  assert.match(settingsSrc, /setUserDefaultCity/);
  assert.match(settingsSrc, /None/);
  assert.match(settingsSrc, /Ciudad predeterminada/);
  assert.match(settingsSrc, /Ninguna/);
});

test('unsigned visitors cannot stay on Account and Settings', () => {
  assert.match(authManagerSrc, /\/account/);
});

test('city header uses Title Case and a visible chevron', () => {
  // 2026-12-11: screenshot city switcher reads "Mexico City ⌄", not
  // CSS-lowercased "mexico city". The chevron was already in the tree.
  const trigger = locationDropdownSrc.match(
    /className=\{`flex items-center[\s\S]*?aria-haspopup="listbox"/
  );
  assert.ok(trigger, 'city header trigger missing');
  assert.doesNotMatch(trigger[0], /\blowercase\b/);
  assert.match(locationDropdownSrc, /FaChevronDown/);
});

test('open hamburger uses an orange outline and a narrower phone panel', () => {
  assert.match(userDropdownSrc, /isOpen[\s\S]{0,180}border-beaming-orange/);
  assert.match(signedInMenu, /w-\[min\(335px,72vw\)\]/);
});
