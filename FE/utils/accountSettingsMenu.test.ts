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

const loggedOutMenu = (() => {
  const start = userDropdownSrc.indexOf('{isOpen && isLoggedOut &&');
  assert.ok(start >= 0, 'logged-out menu block missing');
  return userDropdownSrc.slice(start);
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
  assert.match(signedInMenu, /language === 'es' \? 'English' : 'Español'/);
});

test('signed-in hamburger shows avatar initials and the display name', () => {
  assert.match(signedInMenu, /initials/);
  assert.match(signedInMenu, /accountMenuName/);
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

test('open hamburger uses a subtle fill, not an orange outline', () => {
  // 2026-12-13: owner asked to drop the orange box around the open
  // hamburger and keep the same bars icon.
  assert.match(userDropdownSrc, /FaBars className="w-6 h-6"/);
  assert.doesNotMatch(userDropdownSrc, /border-beaming-orange/);
  assert.match(userDropdownSrc, /isOpen[\s\S]{0,220}bg-white\/10/);
});

test('hamburger panels use lighter charcoal, a soft shadow, and no border', () => {
  // 2026-12-13: #303030 is the charcoal already used on the radar map.
  assert.match(userDropdownSrc, /#303030/);
  assert.match(userDropdownSrc, /shadow-\[/);
  const signedPanel = signedInMenu.match(
    /className="absolute right-0[\s\S]*?"/
  );
  const loggedOutPanel = loggedOutMenu.match(
    /className="absolute right-0[\s\S]*?"/
  );
  assert.ok(signedPanel, 'signed-in panel class missing');
  assert.ok(loggedOutPanel, 'logged-out panel class missing');
  assert.doesNotMatch(signedPanel[0], /\bborder\b/);
  assert.doesNotMatch(loggedOutPanel[0], /\bborder\b/);
});

test('logged-out hamburger is left-aligned with one-line orange login', () => {
  // 2026-12-13: the public menu used to center About/FAQ and language
  // under Login or Sign Up, with flags and extra padding.
  assert.match(loggedOutMenu, /items-start|text-left/);
  assert.doesNotMatch(loggedOutMenu, /text-center/);
  assert.match(
    loggedOutMenu,
    /\{language === 'es' \? 'Iniciar sesión o registrarse' : 'Login or Sign Up'\}/
  );
  assert.match(loggedOutMenu, /whitespace-nowrap/);
  assert.match(loggedOutMenu, /text-beaming-orange/);
  assert.match(loggedOutMenu, /border-t/);
});

test('logged-out About and language rows are off-white with simple icons', () => {
  assert.match(loggedOutMenu, /\{language === 'es' \? 'Acerca de' : 'About \/ FAQ'\}/);
  assert.match(loggedOutMenu, /HiOutlineInformationCircle/);
  assert.match(loggedOutMenu, /HiOutlineGlobeAlt|FiGlobe/);
  assert.match(loggedOutMenu, /text-off-white/);
  assert.match(loggedOutMenu, /language === 'es' \? 'English' : 'Español'/);
  assert.doesNotMatch(loggedOutMenu, /🇲🇽|🇺🇸|Switch to/);
});

test('hamburger language row shows only the language the user can switch to', () => {
  assert.match(userDropdownSrc, /language === 'es' \? 'English' : 'Español'/);
  assert.doesNotMatch(userDropdownSrc, /Switch to/);
  assert.doesNotMatch(userDropdownSrc, /🇲🇽|🇺🇸/);
  assert.match(userDropdownSrc, /HiOutlineGlobeAlt|FiGlobe/);
});

test('logged-out hamburger keeps the same destinations', () => {
  assert.match(loggedOutMenu, /\/login\/es/);
  assert.match(loggedOutMenu, /\/login/);
  assert.match(loggedOutMenu, /handleNavigation\('\/about'\)/);
  assert.match(
    loggedOutMenu,
    /handleLanguageChange\(language === 'es' \? 'en' : 'es'\)/
  );
});

test('logged-out hamburger touch rows stay compact but tappable', () => {
  assert.match(loggedOutMenu, /min-h-\[44px\]/);
  assert.doesNotMatch(loggedOutMenu, /py-3\.5/);
  assert.doesNotMatch(loggedOutMenu, /pb-4/);
  assert.doesNotMatch(loggedOutMenu, /mb-4/);
  assert.doesNotMatch(loggedOutMenu, /mb-5/);
});

test('Favorites, About, and Account and Settings are real links', () => {
  // 2026-12-11: those three rows used a click handler. Home still works
  // because it can stay on the current city. Real hrefs make the phone
  // open the destination even if the click handler does not navigate.
  assert.match(signedInMenu, /href=\{language === 'es' \? '\/favorites\/es\/' : '\/favorites\/'\}/);
  assert.match(signedInMenu, /href=\{language === 'es' \? '\/about\/es\/' : '\/about\/'\}/);
  assert.match(signedInMenu, /href=\{language === 'es' \? '\/account\/es\/' : '\/account\/'\}/);
});

test('Account and Settings matches the grouped city list screenshot', () => {
  const settingsSrc = readFileSync(
    join(here, '../components/Dashboard/AccountSettings.tsx'),
    'utf8'
  );
  assert.match(settingsSrc, /Choose the city that opens after you log in/);
  assert.match(settingsSrc, /Username/);
  assert.match(settingsSrc, /setUserUsername/);
  assert.match(settingsSrc, /rounded-\[24px\]/);
  assert.match(settingsSrc, /None/);
});

test('Account and Settings saves only from the Save button', () => {
  // 2026-12-11: tapping a city or leaving the username field used to write
  // immediately. The owner asked for one Save at the bottom, then leave.
  const settingsSrc = readFileSync(
    join(here, '../components/Dashboard/AccountSettings.tsx'),
    'utf8'
  );
  assert.match(settingsSrc, /language === 'es' \? 'Guardar' : 'Save'/);
  assert.doesNotMatch(settingsSrc, /onBlur/);
  assert.doesNotMatch(settingsSrc, /onClick=\{\(\) => \{\s*if \(!slug\) return;\s*void saveDefaultCity/);
  assert.match(settingsSrc, /setUserUsername/);
  assert.match(settingsSrc, /setUserDefaultCity/);
  assert.match(settingsSrc, /router\.push\(exitPath\)/);
});

test('username field does not invite phone autofill of an old account name', () => {
  const settingsSrc = readFileSync(
    join(here, '../components/Dashboard/AccountSettings.tsx'),
    'utf8'
  );
  assert.match(settingsSrc, /autoComplete="off"/);
  assert.doesNotMatch(settingsSrc, /autoComplete="username"/);
});

test('signed-in menu shows a saved username and never the string null', () => {
  assert.match(userDropdownSrc, /userUsername/);
  assert.match(userDropdownSrc, /cleanAccountLabel/);
});
