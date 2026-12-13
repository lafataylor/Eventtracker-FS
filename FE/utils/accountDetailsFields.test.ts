// Run: npm test
// Permanent details dropdown must offer Offerings next to Genres.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const detailsPageSrc = readFileSync(
  join(here, '../pages/admin/details/index.tsx'),
  'utf8',
);
const adminInterfaceSrc = readFileSync(
  join(here, '../interface/adminInterface.tsx'),
  'utf8',
);

test('details page labels Offerings next to Genres', () => {
  const genresAt = detailsPageSrc.indexOf("genres: 'Genres'");
  const offeringAt = detailsPageSrc.indexOf("offering: 'Offerings'");
  assert.notEqual(genresAt, -1);
  assert.notEqual(offeringAt, -1);
  assert.ok(
    offeringAt > genresAt,
    'Offerings should be listed after Genres on the details page',
  );
});

test('DetailFieldName includes offering after genres', () => {
  assert.match(adminInterfaceSrc, /\|\s*'genres'/);
  assert.match(adminInterfaceSrc, /\|\s*'offering'/);
  const genresAt = adminInterfaceSrc.indexOf("| 'genres'");
  const offeringAt = adminInterfaceSrc.indexOf("| 'offering'");
  assert.ok(offeringAt > genresAt);
});
