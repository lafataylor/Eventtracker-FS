// Run: npm test
// PWA helpers live in locationSlug.ts (no sibling imports) so node --test loads.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  ADMIN_PWA_START_URL,
  WEB_MANIFEST_PATH,
  buildWebManifest,
  isAdminAppPath,
  normalizeAppPath,
  pwaManifestHref,
  pwaStartUrlFromPath,
  rootRedirectPath,
  sanitizeManifestStartUrl,
} from './locationSlug.ts';

const here = dirname(fileURLToPath(import.meta.url));
const appSrc = readFileSync(join(here, '../pages/_app.tsx'), 'utf8');
const documentSrc = readFileSync(
  join(here, '../pages/_document.tsx'),
  'utf8'
);
const middlewareSrc = readFileSync(join(here, '../middleware.ts'), 'utf8');
const nextConfigSrc = readFileSync(join(here, '../next.config.js'), 'utf8');
const locationSlugSrc = readFileSync(join(here, './locationSlug.ts'), 'utf8');
const manifestApiSrc = readFileSync(
  join(here, '../pages/api/manifest.ts'),
  'utf8'
);

test('pwaStartUrlFromPath keeps the city you are browsing', () => {
  assert.equal(pwaStartUrlFromPath('/losangeles/'), '/losangeles/');
  assert.equal(pwaStartUrlFromPath('/losangeles'), '/losangeles/');
  assert.equal(pwaStartUrlFromPath('/es/tokyo/?x=1'), '/es/tokyo/');
  assert.equal(pwaStartUrlFromPath('/mexicocity/'), '/mexicocity/');
});

test('pwaStartUrlFromPath falls back to root off city and admin pages', () => {
  assert.equal(pwaStartUrlFromPath('/'), '/');
  assert.equal(pwaStartUrlFromPath('/favorites/'), '/');
  assert.equal(pwaStartUrlFromPath('/about'), '/');
  assert.equal(pwaStartUrlFromPath('/event/share/12'), '/');
});

test('pwaStartUrlFromPath keeps Admin on /admin/ (LAF-209)', () => {
  assert.equal(pwaStartUrlFromPath('/admin'), ADMIN_PWA_START_URL);
  assert.equal(pwaStartUrlFromPath('/admin/'), ADMIN_PWA_START_URL);
  assert.equal(pwaStartUrlFromPath('/admin/events/'), ADMIN_PWA_START_URL);
  assert.equal(pwaStartUrlFromPath('/admin/duplicates?x=1'), ADMIN_PWA_START_URL);
  assert.equal(pwaStartUrlFromPath('/admin/login/'), ADMIN_PWA_START_URL);
  assert.equal(isAdminAppPath('/admin/settings/'), true);
  assert.equal(isAdminAppPath('/losangeles/'), false);
});

test('sanitizeManifestStartUrl rejects unsafe and reserved starts', () => {
  assert.equal(sanitizeManifestStartUrl('/losangeles/'), '/losangeles/');
  assert.equal(sanitizeManifestStartUrl('/es/berlin'), '/es/berlin/');
  assert.equal(sanitizeManifestStartUrl('https://evil.example/'), '/');
  assert.equal(sanitizeManifestStartUrl('//evil.example/x'), '/');
  assert.equal(sanitizeManifestStartUrl('/admin/'), ADMIN_PWA_START_URL);
  assert.equal(sanitizeManifestStartUrl('/admin/events/'), ADMIN_PWA_START_URL);
  assert.equal(sanitizeManifestStartUrl('/favorites/'), '/');
  assert.equal(sanitizeManifestStartUrl('/api/secret'), '/');
  assert.equal(sanitizeManifestStartUrl(undefined), '/');
  assert.equal(sanitizeManifestStartUrl(['/tokyo/', '/nope/']), '/tokyo/');
});

test('buildWebManifest keeps site-wide scope and city/admin start_url', () => {
  const manifest = buildWebManifest('/losangeles/');
  assert.equal(manifest.scope, '/');
  assert.equal(manifest.display, 'standalone');
  assert.equal(manifest.start_url, '/losangeles/');
  assert.equal(buildWebManifest('/').start_url, '/');
  assert.equal(buildWebManifest('https://evil.test').start_url, '/');
  assert.equal(buildWebManifest('/admin/events/').start_url, ADMIN_PWA_START_URL);
});

test('pwaManifestHref passes start for city and admin pages', () => {
  assert.equal(pwaManifestHref('/favorites/'), WEB_MANIFEST_PATH);
  assert.equal(
    pwaManifestHref('/losangeles/'),
    `${WEB_MANIFEST_PATH}?start=${encodeURIComponent('/losangeles/')}`
  );
  assert.equal(
    pwaManifestHref('/admin/events/'),
    `${WEB_MANIFEST_PATH}?start=${encodeURIComponent(ADMIN_PWA_START_URL)}`
  );
});

test('rootRedirectPath prefers lastCity over Mexico City', () => {
  assert.equal(rootRedirectPath('/', 'losangeles'), '/losangeles/');
  assert.equal(rootRedirectPath('/es/', 'tokyo'), '/es/tokyo/');
  assert.equal(rootRedirectPath('/', null), '/mexicocity/');
  assert.equal(rootRedirectPath('/es', ''), '/es/mexicocity/');
});

test('normalizeAppPath strips query and adds trailing slash', () => {
  assert.equal(normalizeAppPath('/tokyo?event=1'), '/tokyo/');
  assert.equal(normalizeAppPath('/'), '/');
});

test('_app wires a dynamic manifest; _document keeps apple-web-app metas', () => {
  assert.match(appSrc, /pwaManifestHref/);
  assert.match(appSrc, /rel="manifest"/);
  assert.match(documentSrc, /apple-mobile-web-app-capable/);
  assert.match(documentSrc, /apple-touch-icon/);
  assert.doesNotMatch(documentSrc, /rel="manifest"/);
  assert.match(manifestApiSrc, /buildWebManifest/);
});

test('middleware restores lastCity on root; next.config no longer hardcodes CDMX', () => {
  assert.match(middlewareSrc, /rootRedirectPath/);
  assert.match(middlewareSrc, /LAST_CITY_STORAGE_KEY/);
  assert.match(middlewareSrc, /pathname === '\/'/);
  assert.doesNotMatch(nextConfigSrc, /destination:\s*'\/mexicocity'/);
  assert.doesNotMatch(nextConfigSrc, /destination:\s*'\/es\/mexicocity'/);
});

test('rememberLastCity also writes a cookie for middleware', () => {
  assert.match(locationSlugSrc, /document\.cookie/);
  assert.match(locationSlugSrc, /LAST_CITY_STORAGE_KEY/);
  assert.match(locationSlugSrc, /max-age=31536000/);
});
