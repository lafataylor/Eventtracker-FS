// Run: npm test
// Permanent details dropdown must offer Offerings next to Genres.
// After 2026-12-12 the field list lives in AccountDetailsEditor, opened
// from Manage Accounts → … → Edit details.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const editorSrc = readFileSync(
  join(here, '../components/Admin/AccountDetailsEditor.tsx'),
  'utf8',
);
const adminInterfaceSrc = readFileSync(
  join(here, '../interface/adminInterface.tsx'),
  'utf8',
);

test('Edit details editor labels Offerings next to Genres', () => {
  const genresAt = editorSrc.indexOf("genres: 'Genres'");
  const offeringAt = editorSrc.indexOf("offering: 'Offerings'");
  assert.notEqual(genresAt, -1);
  assert.notEqual(offeringAt, -1);
  assert.ok(
    offeringAt > genresAt,
    'Offerings should be listed after Genres in the Edit details field list',
  );
});

test('DetailFieldName includes offering after genres', () => {
  assert.match(adminInterfaceSrc, /\|\s*'genres'/);
  assert.match(adminInterfaceSrc, /\|\s*'offering'/);
  const genresAt = adminInterfaceSrc.indexOf("| 'genres'");
  const offeringAt = adminInterfaceSrc.indexOf("| 'offering'");
  assert.ok(offeringAt > genresAt);
});

test('detail edit save uses the PUT body when there is no data wrapper', () => {
  assert.match(
    editorSrc,
    /onUpdated\(res\.data\?\.data \?\? res\.data\)/,
  );
});
