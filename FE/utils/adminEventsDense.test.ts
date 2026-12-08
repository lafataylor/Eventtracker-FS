// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  ADMIN_EVENTS_ICON_BTN_PX,
  ADMIN_EVENTS_MOBILE_CHROME_PX,
  ADMIN_EVENTS_MOBILE_CITY_BAR_PX,
  ADMIN_EVENTS_MOBILE_HEADER_PX,
  ADMIN_EVENTS_MOBILE_HEADER_TOOLBAR_PX,
  ADMIN_EVENTS_MOBILE_TOOLBAR_PX,
  adminEventsDenseCityBarClass,
  adminEventsDenseContentPadClass,
  adminEventsDenseEditOverlayClass,
  adminEventsDenseEditSheetClass,
  adminEventsDenseIconBtnClass,
  adminEventsDenseMainPaneClass,
  adminEventsDenseScrollSpacerClass,
  adminEventsDenseSelectBtnClass,
  adminEventsDenseToolbarClass,
  adminEventsListWrapClass,
  adminEventsSectionBodyClass,
  adminEventsSectionHeaderClass,
  shouldHideAdminChrome,
} from './adminEventsDense.ts';

test('dense Events header/toolbar/city sizes match owner range', () => {
  assert.ok(
    ADMIN_EVENTS_MOBILE_HEADER_PX >= 52 && ADMIN_EVENTS_MOBILE_HEADER_PX <= 56
  );
  // Toolbar clears SearchBar h-12 + py-2 (= 64), not the 56px header.
  assert.equal(ADMIN_EVENTS_MOBILE_TOOLBAR_PX, 64);
  assert.equal(ADMIN_EVENTS_MOBILE_CITY_BAR_PX, 64);
  assert.equal(
    ADMIN_EVENTS_MOBILE_HEADER_TOOLBAR_PX,
    ADMIN_EVENTS_MOBILE_HEADER_PX + ADMIN_EVENTS_MOBILE_TOOLBAR_PX
  );
  assert.equal(ADMIN_EVENTS_MOBILE_HEADER_TOOLBAR_PX, 120);
  assert.equal(
    ADMIN_EVENTS_MOBILE_CHROME_PX,
    ADMIN_EVENTS_MOBILE_HEADER_TOOLBAR_PX + ADMIN_EVENTS_MOBILE_CITY_BAR_PX
  );
  // LAF-203: city bar is in the chrome stack (was 120 without it).
  assert.equal(ADMIN_EVENTS_MOBILE_CHROME_PX, 184);
  assert.ok(
    ADMIN_EVENTS_ICON_BTN_PX >= 40 && ADMIN_EVENTS_ICON_BTN_PX <= 44
  );
});

test('main pane uses 12px horizontal padding on mobile', () => {
  const cls = adminEventsDenseMainPaneClass();
  assert.match(cls, /\bpx-3\b/);
  assert.match(cls, /\bmd:px-8\b/);
  assert.match(cls, /\bpt-0\b/);
  assert.match(cls, /\bmd:pt-8\b/);
});

test('main pane top pad does not toggle with chrome hide (LAF-81)', () => {
  // Was: shown pt-[56px] / hidden pt-0. That layout flip jumped the list
  // and could collapse maxScroll so the owner could not scroll down.
  const cls = adminEventsDenseMainPaneClass();
  assert.doesNotMatch(cls, /pt-\[56px\]/);
  assert.match(cls, /\bpt-0\b/);
  assert.match(cls, /\bmd:pt-8\b/);
});

test('scroll body has no collapsing sticky top pad (LAF-81)', () => {
  const cls = adminEventsDenseContentPadClass();
  assert.match(cls, /\bpt-0\b/);
  assert.doesNotMatch(cls, /\bpt-16\b/);
  assert.doesNotMatch(cls, /\bpt-2\b/);
});

test('in-flow spacer clears header+toolbar+city and is mobile-only', () => {
  const cls = adminEventsDenseScrollSpacerClass();
  assert.match(cls, /\bmd:hidden\b/);
  assert.match(cls, /h-\[184px\]/);
  assert.match(cls, /\bshrink-0\b/);
  assert.match(cls, /\bpointer-events-none\b/);
});

test('edit overlay stacks above city bar and dense chrome (LAF-219)', () => {
  // Public and Manage Events share one full-viewport sheet. City sticky
  // Search is z-50; Manage Events header/toolbar/city are z-40/35/34.
  // Dense used to sit at z-20 under a top-[184px] offset so chrome stayed
  // visible — the orange city bar still painted across the edit dialog
  // (owner 2026-12-07: "Berlin 221 events" over The Dark Monday).
  const plain = adminEventsDenseEditOverlayClass(false);
  assert.match(plain, /\bfixed\b/);
  assert.match(plain, /\btop-0\b/);
  assert.match(plain, /\bh-full\b/);
  assert.match(plain, /z-\[60\]/);
  assert.doesNotMatch(plain, /(?:^|\s)z-20(?:\s|$)/);
  assert.doesNotMatch(plain, /top-\[184px\]/);
  // LAF-183: dim the city list under the sheet (was transparent; list peeked).
  assert.match(plain, /bg-black\/70/);

  const dense = adminEventsDenseEditOverlayClass(true);
  assert.match(dense, /\bfixed\b/);
  assert.match(dense, /\btop-0\b/);
  assert.match(dense, /\bh-full\b/);
  assert.match(dense, /z-\[60\]/);
  assert.match(dense, /bg-black\/70/);
  assert.doesNotMatch(dense, /(?:^|\s)z-20(?:\s|$)/);
  assert.doesNotMatch(dense, /top-\[184px\]/);
  assert.doesNotMatch(dense, /h-\[calc\(100%-184px\)\]/);

  // City bar / toolbar / header must stay below the sheet.
  const cityBar = adminEventsDenseCityBarClass(false);
  assert.match(cityBar, /z-\[34\]/);
  const toolbar = adminEventsDenseToolbarClass(false);
  assert.match(toolbar, /z-\[35\]/);

  // List in-flow spacer contract unchanged (LAF-81 / #66 / LAF-203).
  const spacer = adminEventsDenseScrollSpacerClass();
  assert.match(spacer, /h-\[184px\]/);
  assert.match(spacer, /\bmd:hidden\b/);
});

test('edit sheet keeps standard gap once overlay is full-viewport', () => {
  assert.equal(adminEventsDenseEditSheetClass(false), 'my-10');
  assert.equal(adminEventsDenseEditSheetClass(true), 'my-10');
});

test('toolbar is one fixed h-16 row under the header and slides away when hidden', () => {
  const shown = adminEventsDenseToolbarClass(false);
  assert.match(shown, /\bfixed\b/);
  assert.match(shown, /top-\[56px\]/);
  assert.match(shown, /\bh-16\b/);
  assert.match(shown, /\bgap-2\b/);
  assert.match(shown, /\bpx-3\b/);
  assert.match(shown, /\btranslate-y-0\b/);
  assert.doesNotMatch(shown, /-translate-y-\[calc/);
  assert.doesNotMatch(shown, /\bpointer-events-none\b/);

  const hidden = adminEventsDenseToolbarClass(true);
  assert.match(hidden, /-translate-y-\[calc\(100%\+56px\)\]/);
  // Off-screen chrome must not steal touches (stuck-scroll follow-up).
  assert.match(hidden, /\bpointer-events-none\b/);
});

test('city bar is fixed under toolbar and slides away with chrome (LAF-203)', () => {
  const shown = adminEventsDenseCityBarClass(false);
  assert.match(shown, /\bfixed\b/);
  assert.match(shown, /top-\[120px\]/);
  assert.match(shown, /\bh-16\b/);
  assert.match(shown, /z-\[34\]/);
  assert.match(shown, /\btranslate-y-0\b/);
  assert.doesNotMatch(shown, /-translate-y-\[calc/);
  assert.doesNotMatch(shown, /\bpointer-events-none\b/);
  // Desktop returns to document flow — not an independent sticky mid-list.
  assert.match(shown, /\bmd:static\b/);
  assert.doesNotMatch(shown, /\bsticky\b/);

  const hidden = adminEventsDenseCityBarClass(true);
  assert.match(hidden, /-translate-y-\[calc\(100%\+120px\)\]/);
  assert.match(hidden, /\bpointer-events-none\b/);
  assert.match(hidden, /\bmd:translate-y-0\b/);
  assert.match(hidden, /\bmd:pointer-events-auto\b/);
});

test('icon buttons are 44px touch targets', () => {
  const cls = adminEventsDenseIconBtnClass();
  assert.match(cls, /\bw-11\b/);
  assert.match(cls, /\bh-11\b/);
  assert.match(cls, /min-w-\[44px\]/);
  assert.match(cls, /min-h-\[44px\]/);
});

test('icon button marks an active filter/sort state', () => {
  const active = adminEventsDenseIconBtnClass(true);
  assert.match(active, /\bbg-pearl-white\b/);
  const idle = adminEventsDenseIconBtnClass(false);
  assert.match(idle, /\bbg-slate-black\b/);
});

test('Select sits beside the label and is mobile-only', () => {
  const cls = adminEventsDenseSelectBtnClass();
  assert.match(cls, /\bmd:hidden\b/);
  assert.match(cls, /min-h-\[40px\]/);
});

test('accordion before: orange connector is desktop-only', () => {
  const cls = adminEventsSectionHeaderClass();
  assert.match(cls, /md:before:absolute/);
  assert.match(cls, /md:before:w-2/);
  assert.match(cls, /md:before:bg-beaming-orange-dark/);
  // Every before: utility must be md:-prefixed (no phone connector bar).
  const beforeUtils = cls.match(/(?:^|\s)((?:md:)?before:[^\s]+)/g) || [];
  assert.ok(beforeUtils.length > 0);
  for (const token of beforeUtils) {
    assert.match(token.trim(), /^md:before:/);
  }
});

test('list wrap grows with cards — no viewport h-full clamp', () => {
  // Owner 2026-11-28: "Showing 12" with only ~3 cards visible was the
  // h-full wrapper + section overflow-hidden clipping the rest.
  const cls = adminEventsListWrapClass();
  assert.match(cls, /\bw-full\b/);
  assert.match(cls, /\bflex\b/);
  assert.match(cls, /\bflex-col\b/);
  assert.doesNotMatch(cls, /\bh-full\b/);
  assert.doesNotMatch(cls, /\boverflow-hidden\b/);
});

test('expanded section body does not clip mobile list to the viewport', () => {
  const collapsed = adminEventsSectionBodyClass(false);
  assert.match(collapsed, /\bflex\b/);
  assert.match(collapsed, /\bflex-col\b/);
  assert.doesNotMatch(collapsed, /\bh-full\b/);
  assert.doesNotMatch(collapsed, /\boverflow-hidden\b/);

  const expanded = adminEventsSectionBodyClass(true);
  assert.match(expanded, /\bw-full\b/);
  // Phone must grow with content so the page scroll body can scroll.
  assert.doesNotMatch(expanded, /(?:^|\s)h-full(?:\s|$)/);
  assert.doesNotMatch(expanded, /(?:^|\s)overflow-hidden(?:\s|$)/);
  // Desktop table still uses its own max-h scroller inside a contained pane.
  assert.match(expanded, /\bmd:h-full\b/);
  assert.match(expanded, /\bmd:overflow-hidden\b/);
});

test('scroll down hides chrome; scroll up reveals; top always shows', () => {
  assert.equal(
    shouldHideAdminChrome({
      scrollTop: 120,
      lastScrollTop: 100,
      currentlyHidden: false,
    }),
    true
  );
  assert.equal(
    shouldHideAdminChrome({
      scrollTop: 80,
      lastScrollTop: 100,
      currentlyHidden: true,
    }),
    false
  );
  assert.equal(
    shouldHideAdminChrome({
      scrollTop: 2,
      lastScrollTop: 40,
      currentlyHidden: true,
    }),
    false
  );
  // Noise under threshold keeps prior state.
  assert.equal(
    shouldHideAdminChrome({
      scrollTop: 104,
      lastScrollTop: 100,
      currentlyHidden: false,
      threshold: 6,
    }),
    false
  );
  assert.equal(
    shouldHideAdminChrome({
      scrollTop: 104,
      lastScrollTop: 100,
      currentlyHidden: true,
      threshold: 6,
    }),
    true
  );
});
