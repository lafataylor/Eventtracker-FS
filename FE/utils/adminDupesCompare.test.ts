// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  ADMIN_DUPES_MOBILE_CHROME_PX,
  ADMIN_DUPES_MOBILE_HEADER_PX,
  ADMIN_DUPES_MOBILE_PAGE_CHROME_PX,
  adminDupesChromeClass,
  adminDupesDeleteAllLabel,
  adminDupesEventColClass,
  adminDupesEventRowClass,
  adminDupesEventWidthClass,
  adminDupesFlaggedHelpText,
  adminDupesGroupActionsClass,
  adminDupesGroupCardClass,
  adminDupesGroupHeaderClass,
  adminDupesHeaderNavClass,
  adminDupesKeepAllLabel,
  adminDupesKeepButtonClass,
  adminDupesListPadClass,
  adminDupesMainPaneClass,
  adminDupesMainPaneExtraClass,
  adminDupesPairsHelpText,
  adminDupesScrollSpacerClass,
  adminDupesSelectAllRowClass,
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
  // Pad so the focused orange ring is not clipped at the top/sides.
  assert.match(cls, /\bpy-1\.5\b/);
  assert.match(cls, /\bpx-0\.5\b/);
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
  // min-w-0 so long offering chips truncate inside the half-width cell.
  assert.match(cls, /\bmin-w-0\b/);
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
  assert.match(idle, /\brounded-2xl\b/);
  assert.match(idle, /\bscroll-mt-2\b/);
  assert.doesNotMatch(idle, /(?:^|\s)p-6(?:\s|$)/);
  assert.doesNotMatch(idle, /\bring-2\b/);

  const active = adminDupesGroupCardClass(true);
  assert.match(active, /\bring-2\b/);
  assert.match(active, /\bring-beaming-orange\b/);
  assert.match(active, /\boverflow-x-hidden\b/);
  assert.match(active, /\brounded-2xl\b/);
  assert.match(active, /\bscroll-mt-2\b/);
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
  // Owner 2027-01-02: the keep is not always the fuller flyer. Help
  // should say the recommended listing is pre-selected, not "fuller flyer".
  assert.match(adminDupesPairsHelpText(), /recommended listing is pre-selected/);
  assert.doesNotMatch(adminDupesPairsHelpText(), /fuller flyer is pre-selected/);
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

test('keep-suggestion label sits directly above Keep this one', () => {
  // Owner 2026-12-06: the keep-suggestion used to sit above the flyer; it
  // belongs immediately above the Keep button.
  // Owner 2027-01-02: the words come from the API reason, not a hardcoded
  // "More text" on every suggested card.
  const flyerThenLabel = duplicatesPageSrc.search(
    /hideFavorite=\{true\}[\s\S]*?\{g\.suggested_keep_reason\}[\s\S]*?adminDupesKeepButtonClass/
  );
  assert.ok(flyerThenLabel >= 0, 'EventCard → keep reason → Keep button order');
  const labelBeforeFlyer = duplicatesPageSrc.search(
    /\{g\.suggested_keep_reason\}[\s\S]*?hideFavorite=\{true\}/
  );
  assert.equal(labelBeforeFlyer, -1, 'keep reason must not appear before EventCard');
  assert.doesNotMatch(duplicatesPageSrc, />More text</);
  assert.match(duplicatesPageSrc, /\{g\.suggested_keep_reason\}/);
});

test('duplicates header is tighter; list pad clears under chrome', () => {
  const pane = adminDupesMainPaneClass();
  assert.match(pane, /\bmd:pt-4\b/);
  assert.doesNotMatch(pane, /\bmd:pt-8\b/);
  assert.match(pane, /\bpx-4\b/);
  assert.match(pane, /\bmd:px-8\b/);
  // Mobile clearance is the spacer, not toggling pt-14 (LAF-81 / LAF-208).
  assert.match(pane, /\bpt-0\b/);
  assert.match(pane, /\boverflow-y-hidden\b/);

  // Legacy extra-string helper kept for import stability.
  const extra = adminDupesMainPaneExtraClass();
  assert.match(extra, /\bmd:pt-4\b/);

  const nav = adminDupesHeaderNavClass();
  assert.match(nav, /\bhidden\b/);
  assert.match(nav, /\bmd:flex\b/);
  assert.match(nav, /\bborder-b-4\b/);
  assert.match(nav, /\bborder-beaming-orange\b/);
  assert.match(nav, /\bpb-1\.5\b/);
  assert.doesNotMatch(nav, /\bpb-3\b/);

  const list = adminDupesListPadClass();
  // More than #180's pt-10 — owner still saw almost no gap under the tabs.
  assert.match(list, /\bpt-12\b/);
  assert.match(list, /\bmd:pt-14\b/);
  assert.match(list, /\bpb-8\b/);
  assert.doesNotMatch(list, /\bpt-10\b/);
  assert.doesNotMatch(list, /(?:^|\s)pt-4(?:\s|$)/);
  assert.doesNotMatch(list, /(?:^|\s)py-8(?:\s|$)/);

  assert.match(duplicatesPageSrc, /adminDupesMainPaneClass\(/);
  assert.match(duplicatesPageSrc, /adminDupesHeaderNavClass\(/);
  assert.match(duplicatesPageSrc, /adminDupesListPadClass\(/);
});

test('mobile chrome heights lock spacer to header + tabs/select-all', () => {
  assert.equal(ADMIN_DUPES_MOBILE_HEADER_PX, 56);
  assert.equal(ADMIN_DUPES_MOBILE_PAGE_CHROME_PX, 88);
  assert.equal(
    ADMIN_DUPES_MOBILE_CHROME_PX,
    ADMIN_DUPES_MOBILE_HEADER_PX + ADMIN_DUPES_MOBILE_PAGE_CHROME_PX
  );
  assert.equal(ADMIN_DUPES_MOBILE_CHROME_PX, 144);
});

test('tabs+select-all chrome is fixed on phone and static on desktop', () => {
  const shown = adminDupesChromeClass(false);
  assert.match(shown, /\bfixed\b/);
  assert.match(shown, /top-\[56px\]/);
  assert.match(shown, /z-\[35\]/);
  assert.match(shown, /\btranslate-y-0\b/);
  assert.match(shown, /\bmd:static\b/);
  assert.match(shown, /\bmd:translate-y-0\b/);
  // Height follows content (tabs, optional select-all); spacer covers the max.
  assert.doesNotMatch(shown, /min-h-\[88px\]/);

  const hidden = adminDupesChromeClass(true);
  assert.match(hidden, /-translate-y-\[calc\(100%\+56px\)\]/);
  assert.match(hidden, /\bpointer-events-none\b/);
  // Desktop never stays translated away.
  assert.match(hidden, /\bmd:translate-y-0\b/);
  assert.match(hidden, /\bmd:pointer-events-auto\b/);
});

test('in-flow spacer clears mobile header+chrome without layout jump', () => {
  const spacer = adminDupesScrollSpacerClass();
  assert.match(spacer, /\bmd:hidden\b/);
  assert.match(spacer, /h-\[144px\]/);
  assert.match(spacer, /\bshrink-0\b/);
  assert.match(spacer, /\bpointer-events-none\b/);
});

test('clicking a duplicate event opens the public sheet with Save and Delete', () => {
  // LAF-271: the flyer click already opens EventDetails via EventCard.
  // Duplicates must show the same public detail as the city page, plus
  // Save and Delete at the bottom — not the Manage Events edit form.
  assert.match(duplicatesPageSrc, /<EventCard/);
  assert.match(
    duplicatesPageSrc,
    /<EventDetails[\s\S]*?isEdit=\{false\}[\s\S]*?adminActions[\s\S]*?locationName=/
  );
  assert.doesNotMatch(duplicatesPageSrc, /<EventDetails\s+isEdit=\{true\}/);
  assert.match(duplicatesPageSrc, /live\.detailsOpen/);
});

test('select-all lives in header chrome, not a list row (LAF-208)', () => {
  assert.match(adminDupesSelectAllRowClass(), /\bflex\b/);
  assert.match(duplicatesPageSrc, /adminDupesChromeClass\(/);
  assert.match(duplicatesPageSrc, /adminDupesSelectAllRowClass\(/);
  assert.match(duplicatesPageSrc, /adminDupesScrollSpacerClass\(/);
  assert.match(duplicatesPageSrc, /shouldHideAdminChrome/);
  assert.match(duplicatesPageSrc, /mobileBarHidden=\{chromeHidden\}/);
  // Select-all label appears in the chrome block only (pairs + flagged).
  const selects = duplicatesPageSrc.match(/Select all loaded/g) || [];
  assert.equal(selects.length, 2);
  // Old in-list bulk toolbar comment must be gone.
  assert.doesNotMatch(duplicatesPageSrc, /\{\/\* Bulk toolbar \*\/\}/);
});
