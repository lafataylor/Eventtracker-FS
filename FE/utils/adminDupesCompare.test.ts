// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  adminDupesDeleteAllLabel,
  adminDupesEventColClass,
  adminDupesEventRowClass,
  adminDupesEventWidthClass,
  adminDupesFlaggedHelpText,
  adminDupesGroupActionsClass,
  adminDupesGroupCardClass,
  adminDupesGroupHeaderClass,
  adminDupesKeepAllLabel,
  adminDupesKeepButtonClass,
  adminDupesPairsHelpText,
  adminDupesViewTabClass,
} from './adminDupesCompare.ts';

const here = dirname(fileURLToPath(import.meta.url));
const duplicatesPageSrc = readFileSync(
  join(here, '../pages/admin/duplicates/index.tsx'),
  'utf8'
);

test('event row is a contained mobile carousel (not free page pan)', () => {
  const cls = adminDupesEventRowClass();
  assert.match(cls, /\bflex\b/);
  // Phone: horizontal snap strip inside the group; md+ wraps as before.
  assert.match(cls, /\bflex-nowrap\b/);
  assert.match(cls, /\bmd:flex-wrap\b/);
  assert.match(cls, /\bgap-2\b/);
  assert.match(cls, /\bmd:gap-4\b/);
  assert.match(cls, /\bw-full\b/);
  assert.match(cls, /\bmin-w-0\b/);
  assert.match(cls, /\bmax-w-full\b/);
  assert.match(cls, /\boverflow-x-auto\b/);
  assert.match(cls, /\bmd:overflow-x-visible\b/);
  assert.match(cls, /\bsnap-x\b/);
  assert.match(cls, /\bsnap-mandatory\b/);
  assert.match(cls, /\boverscroll-x-contain\b/);
});

test('event column is half-width on phone so two sit side-by-side', () => {
  const cls = adminDupesEventColClass(false);
  // Half of gap-2 (0.5rem) → calc(50% - 0.25rem); not full-width stack.
  assert.match(cls, /w-\[calc\(50%-0\.25rem\)\]/);
  assert.match(cls, /\bmd:w-56\b/);
  assert.match(cls, /\bmin-w-0\b/);
  assert.match(cls, /\bshrink-0\b/);
  assert.match(cls, /\bsnap-start\b/);
  assert.doesNotMatch(cls, /(?:^|\s)w-56(?:\s|$)/);
  assert.doesNotMatch(cls, /(?:^|\s)w-full(?:\s|$)/);
});

test('focused event column keeps the orange ring', () => {
  const cls = adminDupesEventColClass(true);
  assert.match(cls, /\bring-2\b/);
  assert.match(cls, /\bring-beaming-orange\b/);
});

test('inner shells fill the column on phone and stay w-56 from md', () => {
  const cls = adminDupesEventWidthClass();
  assert.match(cls, /\bw-full\b/);
  assert.match(cls, /\bmd:w-56\b/);
  assert.doesNotMatch(cls, /(?:^|\s)w-56(?:\s|$)/);
});

test('Keep button matches column width on phone', () => {
  const cls = adminDupesKeepButtonClass();
  assert.match(cls, /\bw-full\b/);
  assert.match(cls, /\bmd:w-56\b/);
  assert.match(cls, /\bbg-beaming-orange\b/);
  assert.doesNotMatch(cls, /(?:^|\s)w-56(?:\s|$)/);
});

test('group card clips horizontal overflow to the orange frame', () => {
  const idle = adminDupesGroupCardClass(false);
  assert.match(idle, /\bp-3\b/);
  assert.match(idle, /\bmd:p-6\b/);
  assert.match(idle, /\bmax-w-full\b/);
  assert.match(idle, /\boverflow-x-hidden\b/);
  assert.doesNotMatch(idle, /(?:^|\s)p-6(?:\s|$)/);
  assert.doesNotMatch(idle, /\bring-2\b/);

  const active = adminDupesGroupCardClass(true);
  assert.match(active, /\bring-2\b/);
  assert.match(active, /\bring-beaming-orange\b/);
  assert.match(active, /\boverflow-x-hidden\b/);
});

test('Keep all / Delete all stay one nowrap unit with spaced key hints', () => {
  const actions = adminDupesGroupActionsClass();
  assert.match(actions, /\bflex\b/);
  assert.match(actions, /\bflex-nowrap\b/);
  assert.match(actions, /\bshrink-0\b/);
  assert.doesNotMatch(actions, /\bflex-wrap\b/);

  const header = adminDupesGroupHeaderClass();
  assert.match(header, /\bflex-wrap\b/);

  // Owner: about two spaces before the keyboard character.
  assert.equal(adminDupesKeepAllLabel(), 'Keep all  [');
  assert.equal(adminDupesDeleteAllLabel(), 'Delete all  ]');
  assert.match(adminDupesKeepAllLabel(), /Keep all {2}\[/);
  assert.match(adminDupesDeleteAllLabel(), /Delete all {2}\]/);
});

test('duplicates page wires overflow + same-line actions (no page x-pan)', () => {
  // Page-level overflow-x-auto let the orange group pan off-screen (LAF-200).
  assert.doesNotMatch(
    duplicatesPageSrc,
    /adminMainPaneClass\([^)]*overflow-x-auto/
  );
  assert.match(duplicatesPageSrc, /adminDupesGroupActionsClass\(/);
  assert.match(duplicatesPageSrc, /adminDupesKeepAllLabel\(/);
  assert.match(duplicatesPageSrc, /adminDupesDeleteAllLabel\(/);
  assert.match(duplicatesPageSrc, /inline:\s*['"]nearest['"]/);
});

test('view tabs stay short and single-line', () => {
  const active = adminDupesViewTabClass(true);
  const idle = adminDupesViewTabClass(false);
  assert.match(active, /\bpy-1\b/);
  assert.match(active, /\btext-sm\b/);
  assert.match(active, /\bwhitespace-nowrap\b/);
  assert.match(active, /\bbg-beaming-orange\b/);
  assert.doesNotMatch(active, /\bpy-2\b/);
  assert.match(idle, /\bpy-1\b/);
  assert.match(idle, /\bborder-stone-gray\b/);
  assert.doesNotMatch(idle, /\bbg-beaming-orange\b/);
});

test('review help copy stays available behind the info control', () => {
  assert.match(adminDupesPairsHelpText(), /fuller flyer is pre-selected/);
  assert.match(adminDupesFlaggedHelpText(), /restore it/);
  assert.match(duplicatesPageSrc, /adminDupesPairsHelpText\(/);
  assert.match(duplicatesPageSrc, /adminDupesFlaggedHelpText\(/);
  assert.match(duplicatesPageSrc, /IoIosInformationCircle/);
  assert.match(duplicatesPageSrc, /showHelp/);
  // Always-on paragraph would put the copy in JSX without the toggle.
  assert.doesNotMatch(
    duplicatesPageSrc,
    /<p className="mt-4 px-3 text-stone-gray max-w-3xl">/
  );
});

test('duplicates page hides favorite hearts on EventCards', () => {
  // Grid EventCard used to ignore hideFavorite; page must pass it, and both
  // EventCard call sites on this page should opt out of hearts.
  const hides = duplicatesPageSrc.match(/hideFavorite=\{true\}/g) || [];
  assert.equal(hides.length, 2);
  assert.match(duplicatesPageSrc, /adminDupesViewTabClass\(/);
});
