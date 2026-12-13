// Run: npm test
// Public login and signup screens (2026-12-13 redesign).
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  AUTH_RETURN_STORAGE_KEY,
  authBackDestination,
  authCopy,
  destinationLanguageLabel,
  publicLoginPath,
  rememberAuthReturnPath,
  signupPayload,
  validateSignup,
} from './authScreens.ts';

const here = dirname(fileURLToPath(import.meta.url));
const pages = {
  loginEn: readFileSync(join(here, '../pages/login/index.tsx'), 'utf8'),
  loginEs: readFileSync(join(here, '../pages/login/es/index.tsx'), 'utf8'),
  registerEn: readFileSync(join(here, '../pages/register/index.tsx'), 'utf8'),
  registerEs: readFileSync(join(here, '../pages/register/es/index.tsx'), 'utf8'),
};
const authScreenSrc = readFileSync(
  join(here, '../components/Auth/AuthScreen.tsx'),
  'utf8'
);

test('signup copy matches the owner screenshot', () => {
  assert.equal(authCopy.en.signupTitle, 'Create an account');
  assert.equal(authCopy.en.signupIntro, 'Discover events and save your favorites.');
  assert.equal(authCopy.en.signupButton, 'Sign up');
  assert.equal(authCopy.en.alreadyHaveAccount, 'Already have an account?');
  assert.equal(authCopy.en.logInLink, 'Log in');
  assert.equal(authCopy.es.signupTitle, 'Crea una cuenta');
  assert.equal(authCopy.es.signupButton, 'Registrarse');
});

test('language selector shows only the destination language', () => {
  assert.equal(destinationLanguageLabel('en'), 'Español');
  assert.equal(destinationLanguageLabel('es'), 'English');
});

test('signup validation keeps email, password length, and first name, and drops confirm-password', () => {
  const empty = validateSignup(
    { email: '', password: '', first_name: '', last_name: '' },
    'en'
  );
  assert.equal(empty.email, 'Please enter a valid email address.');
  assert.equal(empty.password, 'Password must be at least 6 characters long.');
  assert.equal(empty.first_name, 'First Name is required.');
  assert.equal(empty.passwordAgain, undefined);

  const short = validateSignup(
    {
      email: 'ada@example.com',
      password: '12345',
      first_name: 'Ada',
      last_name: '',
    },
    'en'
  );
  assert.equal(short.password, 'Password must be at least 6 characters long.');

  const ok = validateSignup(
    {
      email: 'ada@example.com',
      password: '123456',
      first_name: 'Ada',
      last_name: 'Lovelace',
    },
    'en'
  );
  assert.deepEqual(ok, {});

  const es = validateSignup(
    { email: 'nope', password: 'abc', first_name: '', last_name: '' },
    'es'
  );
  assert.equal(es.email, 'Por favor, ingresa una dirección de correo electrónico válida.');
  assert.equal(es.password, 'La contraseña debe tener al menos 6 caracteres.');
  assert.equal(es.first_name, 'El nombre es obligatorio.');
});

test('register API payload sends the password once; confirmation was frontend-only', () => {
  assert.deepEqual(
    signupPayload({
      email: 'ada@example.com',
      password: 'secret1',
      first_name: 'Ada',
      last_name: 'Lovelace',
      description: '',
    }),
    {
      email: 'ada@example.com',
      password: 'secret1',
      first_name: 'Ada',
      last_name: 'Lovelace',
      description: '',
    }
  );
});

test('public login and signup pages no longer show the brown card, confirm-password field, or flag language switch', () => {
  for (const [name, src] of Object.entries(pages)) {
    assert.doesNotMatch(src, /bg-beaming-orange opacity-30/, `${name} still has the brown overlay`);
    assert.doesNotMatch(src, /passwordAgain/, `${name} still has confirm password`);
    assert.doesNotMatch(src, /Switch to 🇲🇽 Español/, `${name} still has the old Spanish switch`);
    assert.doesNotMatch(src, /Switch to 🇺🇸 English/, `${name} still has the old English switch`);
    assert.match(src, /AuthScreen/, `${name} should use the shared auth screen`);
  }
  assert.doesNotMatch(pages.registerEn, />\s*Register\s*</);
});

test('shared auth screen has a back arrow, charcoal fields, globe language switch, and left-aligned heading', () => {
  assert.match(authScreenSrc, /aria-label=\{copy\.backAria\}/);
  assert.match(authScreenSrc, /HiOutlineGlobeAlt/);
  assert.match(authScreenSrc, /destinationLanguageLabel/);
  assert.match(authScreenSrc, /text-left/);
  assert.match(authScreenSrc, /bg-\[#252322\]/);
  assert.match(authScreenSrc, /border-\[#413F3E\]/);
  assert.match(authScreenSrc, /min-h-\[48px\]|min-h-\[3rem\]|h-12|py-3\.5/);
  assert.doesNotMatch(authScreenSrc, /passwordAgain/);
  assert.doesNotMatch(authScreenSrc, /Switch to/);
  assert.match(authScreenSrc, /IoArrowBack/);
  assert.doesNotMatch(authScreenSrc, /IoClose|HiOutlineX|×/);
});

test('entering login from a city page stores that page so back can return there', () => {
  assert.equal(AUTH_RETURN_STORAGE_KEY, 'authReturnTo');
  assert.equal(
    rememberAuthReturnPath('/losangeles/', '/login'),
    '/losangeles/'
  );
  assert.equal(
    rememberAuthReturnPath('/es/berlin/?view=list', '/login'),
    '/es/berlin/?view=list'
  );
});

test('language switch and login-to-signup keep the original return page', () => {
  assert.equal(rememberAuthReturnPath('/login', '/login/es'), null);
  assert.equal(rememberAuthReturnPath('/login', '/register'), null);
  assert.equal(rememberAuthReturnPath('/register/es', '/login/es'), null);
});

test('back from login after a signed-out heart tap returns to the page they left', () => {
  assert.equal(
    authBackDestination('/losangeles/', 'en'),
    '/losangeles/'
  );
  assert.equal(
    authBackDestination('/es/mexicocity/', 'es'),
    '/es/mexicocity/'
  );
  assert.equal(authBackDestination(null, 'en'), '/mexicocity/');
  assert.equal(authBackDestination('/login', 'en'), '/mexicocity/');
  assert.equal(authBackDestination('https://evil.example/', 'en'), '/mexicocity/');
});

test('AuthManager records the page a signed-out visitor left before login', () => {
  const authManagerSrc = readFileSync(
    join(here, '../layout/AuthManager.tsx'),
    'utf8'
  );
  assert.match(authManagerSrc, /rememberAuthReturnPath/);
  assert.match(authManagerSrc, /AUTH_RETURN_STORAGE_KEY/);
});

test('Spanish pages send signed-out visitors to Spanish login', () => {
  // 2026-12-13: a heart tap on /es/losangeles opened English /login.
  assert.equal(publicLoginPath('es'), '/login/es');
  assert.equal(publicLoginPath('en'), '/login');
  assert.equal(publicLoginPath(undefined, '/es/losangeles/'), '/login/es');
  assert.equal(publicLoginPath(undefined, '/favorites/es/'), '/login/es');
  assert.equal(publicLoginPath(undefined, '/losangeles/'), '/login');
});

test('Spanish heart tap stores the Spanish city page for the back arrow', () => {
  assert.equal(
    rememberAuthReturnPath('/es/losangeles/', '/login/es'),
    '/es/losangeles/'
  );
  assert.equal(
    authBackDestination('/es/losangeles/', 'es'),
    '/es/losangeles/'
  );
});

test('hearts and event details open login in the page language', () => {
  const eventCardSrc = readFileSync(
    join(here, '../components/Dashboard/EventCard.tsx'),
    'utf8'
  );
  const eventDetailsSrc = readFileSync(
    join(here, '../components/Dashboard/EventDetails.tsx'),
    'utf8'
  );
  assert.match(eventCardSrc, /publicLoginPath/);
  assert.match(eventDetailsSrc, /publicLoginPath/);
  assert.doesNotMatch(eventCardSrc, /router\.push\('\/login'\)/);
  assert.doesNotMatch(eventDetailsSrc, /router\.push\('\/login'\)/);
});

test('Spanish hamburger Login or Sign Up still opens Spanish login', () => {
  const userDropdownSrc = readFileSync(
    join(here, '../components/Dashboard/UserDropdown.tsx'),
    'utf8'
  );
  const spanishCitySrc = readFileSync(
    join(here, '../pages/es/[location-name]/index.tsx'),
    'utf8'
  );
  assert.match(userDropdownSrc, /language === 'es' \? '\/login\/es' : '\/login'/);
  assert.match(spanishCitySrc, /language="es"/);
  assert.match(spanishCitySrc, /isLoggedOut=\{true\}/);
});
