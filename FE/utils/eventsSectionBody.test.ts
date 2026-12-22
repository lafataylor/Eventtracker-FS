// Run: npm test
//
// Day sections clip their body with rounded-b-xl overflow-clip. List, grid,
// and masonry used p-0 pt-5 with no bottom padding, so the last row sat on
// that clip. Measured 2026-12-22 on the phone grid: the 12px corner cut the
// bottom-left of the first venue letter (Pappy, Zebulon). Keep the rounded
// clip; pad the last line by that same 12px (pb-3).
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { eventsSectionBodyClass } from './eventsSectionBody.ts';

const here = dirname(fileURLToPath(import.meta.url));
const sectionSrc = readFileSync(
  join(here, '../components/Dashboard/EventsSection.tsx'),
  'utf8'
);

test('list, grid, and masonry keep the rounded clip and pad the last row', () => {
  for (const opts of [
    { isList: true, isImageTile: false, hasEvents: true, showMap: false },
    { isList: false, isImageTile: true, hasEvents: true, showMap: false },
  ]) {
    const cls = eventsSectionBodyClass(opts);
    assert.match(cls, /\brounded-b-xl\b/);
    assert.match(cls, /\boverflow-clip\b/);
    assert.match(cls, /\bp-0\b/);
    assert.match(cls, /\bpt-5\b/);
    // 12px = rounded-b-xl radius, so the last venue line clears the corner.
    assert.match(cls, /\bpb-3\b/);
    assert.doesNotMatch(cls, /\bpb-0\b/);
  }
});

test('empty or loading sections keep the padded stone body', () => {
  const cls = eventsSectionBodyClass({
    isList: false,
    isImageTile: true,
    hasEvents: false,
    showMap: false,
  });
  assert.match(cls, /\brounded-b-xl\b/);
  assert.match(cls, /\boverflow-clip\b/);
  assert.match(cls, /\bp-6\b/);
  assert.match(cls, /\bpt-8\b/);
});

test('map body stays flush; radar/map do not pick up the tile pad', () => {
  const cls = eventsSectionBodyClass({
    isList: false,
    isImageTile: false,
    hasEvents: true,
    showMap: true,
  });
  assert.match(cls, /\bp-0\b/);
  assert.match(cls, /\bpt-0\b/);
  assert.match(cls, /\bmb-8\b/);
  assert.doesNotMatch(cls, /\bpb-3\b/);
});

test('EventsSection uses the shared body class helper', () => {
  assert.match(sectionSrc, /from '\.\.\/\.\.\/utils\/eventsSectionBody'/);
  assert.match(sectionSrc, /eventsSectionBodyClass\(/);
  assert.doesNotMatch(
    sectionSrc,
    /p-0 pt-5': 'p-6 pt-8'/,
    'tile body padding lives in eventsSectionBodyClass, not inline'
  );
});
