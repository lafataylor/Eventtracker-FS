// Dense mobile chrome for admin Manage Events (owner 2026-11-27).
// Header 52–56px + 2px orange rule; Search+Filter+Sort+More on one row;
// city/events orange bar under that; Select beside the city trigger;
// hide the whole stack on scroll-down, reveal on up.
// Desktop (md+) is unchanged — these helpers are mobile-only class strings.
//
// 2026-11-27 follow-up (LAF-68): clearance must match header 56 + toolbar 64.
// 2026-11-29 (LAF-81): do NOT collapse layout padding when chrome hides —
// toggling pt-[56px]/pt-16 ↔ pt-0/pt-2 shrank the scroll range by ~112px,
// which jumped the list and could leave maxScroll≈0 (stuck, cannot scroll
// down). Fixed chrome hides with transform only; an in-flow spacer inside
// the scroll content clears the overlay and scrolls away naturally (no
// leftover black bar, no layout jump). The accordion `before:` orange
// connector stays desktop-only.
//
// 2026-12-06 (LAF-203): city/events bar joins the fixed chrome stack instead
// of a separate sticky top-[120px] that stayed mid-list while the header hid.

/** Fixed mobile admin bar height (includes 2px orange bottom border). */
export const ADMIN_EVENTS_MOBILE_HEADER_PX = 56;

/**
 * Fixed mobile search toolbar height.
 * SearchBar is h-12 (48) + toolbar py-2 (16) = 64. Keep the toolbar
 * itself at h-16 so pad and chrome stay in lockstep.
 */
export const ADMIN_EVENTS_MOBILE_TOOLBAR_PX = 64;

/**
 * Fixed mobile city/events bar under the toolbar (orange pill + Select).
 * Matches toolbar h-16 so the stack stays in lockstep with the spacer.
 */
export const ADMIN_EVENTS_MOBILE_CITY_BAR_PX = 64;

/** Header + toolbar under the fixed overlay (city bar sits below this). */
export const ADMIN_EVENTS_MOBILE_HEADER_TOOLBAR_PX =
  ADMIN_EVENTS_MOBILE_HEADER_PX + ADMIN_EVENTS_MOBILE_TOOLBAR_PX;

/** Full mobile chrome: header + toolbar + city bar (in-flow spacer height). */
export const ADMIN_EVENTS_MOBILE_CHROME_PX =
  ADMIN_EVENTS_MOBILE_HEADER_TOOLBAR_PX + ADMIN_EVENTS_MOBILE_CITY_BAR_PX;

/** Touch target for icon-only Filter / Sort / More. */
export const ADMIN_EVENTS_ICON_BTN_PX = 44;

/**
 * Decide whether chrome should hide after a scroll delta.
 * Small wiggles under the threshold are ignored so the bar does not flicker.
 */
export function shouldHideAdminChrome(opts: {
  scrollTop: number;
  lastScrollTop: number;
  currentlyHidden: boolean;
  /** Pixels of movement before a direction change counts. */
  threshold?: number;
  /** Always show when near the top of the list. */
  topRevealPx?: number;
}): boolean {
  const threshold = opts.threshold ?? 6;
  const topRevealPx = opts.topRevealPx ?? 8;
  const { scrollTop, lastScrollTop, currentlyHidden } = opts;
  const delta = scrollTop - lastScrollTop;

  if (scrollTop <= topRevealPx) return false;
  if (delta > threshold) return true;
  if (delta < -threshold) return false;
  return currentlyHidden;
}

/**
 * Mobile Events main pane: 12px sides, full-height flex column.
 * Top clearance for the fixed header/toolbar lives in the scroll-body
 * spacer (adminEventsDenseScrollSpacerClass) — not as toggling pt-* here —
 * so hide-on-scroll cannot change layout height (LAF-81).
 */
export function adminEventsDenseMainPaneClass(): string {
  return (
    'min-w-0 flex-1 h-full font-montserrat flex flex-col text-off-white ' +
    'overflow-x-hidden md:overflow-x-auto overflow-y-hidden ' +
    'px-3 md:px-8 pt-0 md:pt-8'
  );
}

/**
 * Scroll body: no sticky top padding that collapses when chrome hides.
 * Mobile clearance is the in-flow spacer; desktop needs no extra pad.
 */
export function adminEventsDenseContentPadClass(): string {
  return 'pt-0';
}

/**
 * In-flow spacer at the top of the Events scroll content.
 * Matches fixed header (56) + toolbar (64) + city bar (64). Because it is
 * real content, it scrolls away as the owner scrolls — chrome can translate
 * off-screen without shrinking scrollHeight or shoving cards (LAF-81).
 */
export function adminEventsDenseScrollSpacerClass(): string {
  return 'md:hidden shrink-0 w-full h-[184px] pointer-events-none';
}

/**
 * Fixed EventDetails / EventCreate overlay.
 *
 * Public (denseAdminChrome false): full-viewport sheet above the city-page
 * sticky search header. City pages pin that nav at z-50 so Radar/Maps cannot
 * cover the city switcher (2026-12-04); with the old z-20 sheet the header
 * hid the title + close X on phone (LAF-179, "Donation Drive"). z-[60]
 * covers the header for the modal. Nested image/map/feedback/action/loading
 * dialogs use z-[70]+ so they stay on top of this sheet.
 *
 * Manage Events dense chrome: Header (z-40) + search toolbar (z-[35]) +
 * city bar (z-[34]) stay above the sheet (z-20). A top-0 overlay put the
 * mobile title under the chrome stack (owner 2026-11-29: "Girls Night,
 * burnt edition" clipped under Search). Offset below the full stack on
 * phone; desktop stays full-viewport. Separate from the list scroll spacer
 * (LAF-81) — do not reuse that for this overlay, and do not toggle list
 * padding here.
 */
export function adminEventsDenseEditOverlayClass(
  denseAdminChrome: boolean
): string {
  if (!denseAdminChrome) {
    // Above city sticky header (z-50); child overlays are z-[70]+.
    // Dim the city list under the sheet so it cannot peek through the
    // my-10 gap and look like a second page blocking the detail (LAF-183).
    return (
      'fixed left-0 top-0 z-[60] h-full overflow-y-auto w-full ' +
      'bg-black/70 backdrop-blur-sm '
    );
  }
  return (
    'fixed left-0 z-20 overflow-y-auto w-full backdrop-blur-sm ' +
    'top-[184px] h-[calc(100%-184px)] md:top-0 md:h-full'
  );
}

/**
 * Sheet margin inside the edit overlay.
 * When the overlay already clears header+toolbar, keep only a small
 * mobile gap (my-10 would add another 40px empty band). Desktop unchanged.
 */
export function adminEventsDenseEditSheetClass(
  denseAdminChrome: boolean
): string {
  if (!denseAdminChrome) return 'my-10';
  return 'mt-3 mb-10 md:my-10';
}

/** One-row mobile toolbar under the header. Fixed h-16; transform-only hide. */
export function adminEventsDenseToolbarClass(chromeHidden: boolean): string {
  const hide = chromeHidden
    ? '-translate-y-[calc(100%+56px)] pointer-events-none'
    : 'translate-y-0';
  return (
    'md:hidden fixed left-0 right-0 top-[56px] z-[35] ' +
    'box-border h-16 flex items-center gap-2 px-3 py-2 bg-midnight ' +
    'border-b border-beaming-orange/30 ' +
    'transition-transform duration-200 ease-out ' +
    hide
  );
}

/**
 * Mobile city/events bar under the search toolbar.
 * Fixed h-16 at top-[120px]; slides away with header+toolbar (LAF-203).
 * Desktop: static in the list flow (no independent sticky mid-list).
 */
export function adminEventsDenseCityBarClass(chromeHidden: boolean): string {
  const hide = chromeHidden
    ? '-translate-y-[calc(100%+120px)] pointer-events-none'
    : 'translate-y-0';
  return (
    'fixed left-0 right-0 top-[120px] z-[34] ' +
    'box-border h-16 flex items-center px-3 ' +
    'bg-midnight/95 backdrop-blur-sm ' +
    'border-b border-beaming-orange/30 ' +
    'transition-transform duration-200 ease-out ' +
    hide +
    ' ' +
    'md:static md:translate-y-0 md:pointer-events-auto ' +
    'md:h-auto md:px-0 md:bg-transparent md:backdrop-blur-none ' +
    'md:border-b-0 md:mb-2 md:transition-none'
  );
}

/** Icon-only Filter / Sort / More: 44px tap target. */
export function adminEventsDenseIconBtnClass(active = false): string {
  const activeCls = active
    ? 'bg-pearl-white text-slate-black border-pearl-white'
    : 'bg-slate-black text-mist-white border-slate-black';
  return (
    'flex items-center justify-center shrink-0 ' +
    'w-11 h-11 min-w-[44px] min-h-[44px] ' +
    'rounded-lg border border-solid relative overflow-clip ' +
    activeCls
  );
}

/** Select / Done beside the section title (mobile only). */
export function adminEventsDenseSelectBtnClass(): string {
  return (
    'md:hidden shrink-0 text-midnight font-semibold text-sm ' +
    'px-2 py-1 min-h-[40px] flex items-center'
  );
}

/**
 * Accordion section header chrome.
 * The `before:` orange right connector is desktop-only — on phone it showed
 * as a thin vertical bar behind the first list card (owner 2026-11-27).
 */
export function adminEventsSectionHeaderClass(): string {
  return (
    'relative rounded-t-xl ' +
    'md:before:absolute md:before:w-2 md:before:h-[50px] ' +
    'md:before:bg-beaming-orange-dark md:before:right-0 ' +
    'md:before:-bottom-[50px] md:before:z-[1] ' +
    'shadow-[0px_0px_40px_rgba(0,0,0,0.05)] shadow-dim-shadow ' +
    'flex items-start gap-4 p-4 z-[1] ' +
    'bg-beaming-orange hover:filter hover:brightness-[90%] hover:cursor-pointer'
  );
}

/**
 * Outer wrapper around Search / Filtered / All Events accordion content.
 * Must grow with the cards — not lock to the viewport height — so the
 * Events page scroll body can scroll past the first few rows.
 */
export function adminEventsListWrapClass(): string {
  // Was `h-full`. With EventsSection's old `h-full overflow-hidden`, that
  // clamped the list to the pane and clipped every card below ~3 while the
  // orange "Showing N event(s)" subtitle still counted the full array
  // (owner 2026-11-28: search "Black friday" → Showing 12, three cards).
  return 'w-full pr-2 flex flex-col gap-2 md:gap-8';
}

/**
 * Accordion body around the event rows.
 * Phone: grow with content (page scroll owns vertical scroll since dense
 * chrome, 2026-11-27). Desktop: keep h-full + overflow-hidden so the
 * table's max-h scroller stays contained.
 */
export function adminEventsSectionBodyClass(isExpanded: boolean): string {
  if (!isExpanded) return 'flex flex-col';
  return 'flex flex-col w-full md:h-full md:overflow-hidden';
}
