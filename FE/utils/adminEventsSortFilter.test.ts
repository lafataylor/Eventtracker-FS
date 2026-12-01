// Run: npm test
// Owner 2026-11-29 phone screenshots: sort options floated as unstyled white
// text over All Events (no menu panel); Filters sheet date row cramped,
// calendar detached, THIS WEEK / + Add Filters misaligned.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  adminDateFieldCalendarClass,
  adminDateFieldShortcutsClass,
  adminDateFieldWrapClass,
  adminFilterAddLinkClass,
  adminFilterFieldsClass,
  adminFilterRemoveIconClass,
  adminFilterRowClass,
  adminFilterSheetClass,
  adminLocationSuggestionItemClass,
  adminLocationSuggestionsClass,
  sortOverlayPanelClass,
} from './adminEventsSortFilter.ts';

test('sort popover is an opaque absolute menu panel on every viewport', () => {
  // Was lg:bg-slate-black + lg:absolute only — phone got bare white labels
  // floating over the orange All Events bar (owner screenshot).
  const cls = sortOverlayPanelClass('popover');
  assert.match(cls, /\bbg-slate-black\b/);
  assert.doesNotMatch(cls, /\blg:bg-slate-black\b/);
  assert.match(cls, /\babsolute\b/);
  assert.doesNotMatch(cls, /\blg:absolute\b/);
  assert.match(cls, /\brounded-lg\b/);
  assert.match(cls, /\bmin-w-/);
  assert.match(cls, /\bz-\[4[0-9]\]|\bz-40\b|\bz-50\b/);
  // Must not be transparent / no-bg on phone.
  assert.doesNotMatch(cls, /\bbg-transparent\b/);
  assert.doesNotMatch(cls, /\bbg-\[#FFFFFF00\]\b/);
});

test('sort inline layout keeps opaque panel for sheet contexts', () => {
  // DashboardFilter mobile embeds sort in a vertical sheet — still needs
  // an opaque container, just not absolute-anchored to a toolbar button.
  const cls = sortOverlayPanelClass('inline');
  assert.match(cls, /\bbg-slate-black\b/);
  assert.match(cls, /\bw-full\b/);
  assert.doesNotMatch(cls, /(?:^|\s)absolute(?:\s|$)/);
});

test('filter sheet is a fixed full-width panel above the mobile toolbar', () => {
  const cls = adminFilterSheetClass();
  assert.match(cls, /\bfixed\b/);
  assert.match(cls, /\bw-full\b/);
  assert.match(cls, /\bbg-charcoal-gray\b/);
  // Bracketed Tailwind tokens: no \b after ], it is not a word char.
  assert.match(cls, /(?:^|\s)h-\[95vh\](?:\s|$)/);
  assert.match(cls, /\boverflow-auto\b/);
  // Above dense toolbar z-[35].
  assert.match(cls, /(?:^|\s)z-40(?:\s|$)|(?:^|\s)z-\[4[0-9]\](?:\s|$)|(?:^|\s)z-50(?:\s|$)/);
  // Desktop keeps the absolute dropdown.
  assert.match(cls, /\blg:absolute\b/);
  assert.match(cls, /\blg:w-auto\b/);
  assert.match(cls, /\blg:h-auto\b/);
});

test('filter rows stack on phone and keep desktop grid', () => {
  const cls = adminFilterRowClass();
  assert.match(cls, /\bflex\b/);
  assert.match(cls, /\bflex-col\b/);
  assert.match(cls, /\bbg-white\b/);
  assert.match(cls, /\brounded-xl\b/);
  // Was grid-cols-2 which cramped Event Date / is / date on ~390px.
  assert.doesNotMatch(cls, /(?:^|\s)grid-cols-2(?:\s|$)/);
  assert.match(cls, /\blg:grid\b/);
  assert.match(cls, /lg:grid-cols-\[auto_1fr_auto\]/);
});

test('filter fields stack full-width on phone', () => {
  const cls = adminFilterFieldsClass();
  assert.match(cls, /\bflex-col\b/);
  assert.match(cls, /\bw-full\b/);
  assert.match(cls, /\blg:flex-row\b/);
  assert.doesNotMatch(cls, /(?:^|\s)grid-cols-2(?:\s|$)/);
});

test('date field wrap and calendar stay a contained opaque popover', () => {
  const wrap = adminDateFieldWrapClass();
  assert.match(wrap, /\brelative\b/);
  assert.match(wrap, /\bw-full\b/);
  assert.match(wrap, /\blg:w-fit\b/);

  const cal = adminDateFieldCalendarClass();
  assert.match(cal, /\babsolute\b/);
  assert.match(cal, /\bbg-slate-black\b/);
  assert.match(cal, /\brounded-lg\b/);
  // Anchor under the input on phone (left-aligned), desktop keeps right.
  assert.match(cal, /\bleft-0\b/);
  assert.match(cal, /\blg:right-0\b/);
  assert.match(cal, /\bz-\[2[0-9]\]|\bz-20\b|\bz-30\b/);
});

test('date shortcuts wrap so This Week does not collide with Add Filters', () => {
  const cls = adminDateFieldShortcutsClass();
  assert.match(cls, /\bflex\b/);
  assert.match(cls, /\bflex-wrap\b/);
  assert.match(cls, /\bgap-/);
  assert.doesNotMatch(cls, /\bflex-nowrap\b/);
});

test('remove-filter X is readable on the white mobile card', () => {
  // Was text-white on bg-white phone cards — invisible on the Filters sheet.
  const cls = adminFilterRemoveIconClass();
  assert.match(cls, /\btext-slate-black\b/);
  assert.match(cls, /\blg:text-white\b/);
});

test('add-filters link stays clear of the calendar popover', () => {
  const cls = adminFilterAddLinkClass();
  assert.match(cls, /\bw-fit\b/);
  assert.match(cls, /\bshrink-0\b/);
  assert.match(cls, /\bmt-/);
});

test('location suggestions list is opaque midnight matching filter inputs', () => {
  // Was bg-main-filter_input_bg (undefined in theme) — transparent; "+ Add
  // more filters" showed through the Event Location value dropdown.
  const cls = adminLocationSuggestionsClass();
  assert.match(cls, /\bbg-midnight\b/);
  assert.doesNotMatch(cls, /main-filter_input_bg/);
  assert.doesNotMatch(cls, /\bbg-transparent\b/);
  assert.match(cls, /\babsolute\b/);
  assert.match(cls, /\bz-10\b|\bz-\[1[0-9]\]/);
  assert.match(cls, /\brounded-md\b|\brounded-lg\b/);

  const item = adminLocationSuggestionItemClass();
  assert.match(item, /\btext-mist-white\b|\btext-white\b/);
  assert.match(item, /\bhover:bg-slate-black\b|\bhover:bg-gunmetal-gray\b/);
  assert.doesNotMatch(item, /hover:bg-gray-100/);
});
