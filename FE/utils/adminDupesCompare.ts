// Mobile side-by-side for admin /duplicates comparison (owner 2026-11-30).
// Desktop keeps the existing w-56 flyer columns. On phone (~390px) fixed
// w-56 + flex-wrap stacked the two events full-width; half-width columns
// (minus half of gap-2) let a pair sit side-by-side without changing the
// EventCard, colors, or review actions.
//
// 2026-12-06 LAF-200: large groups could pan horizontally past the orange
// group ring (page overflow-x-auto + scrollIntoView inline). Phone row is
// now a snap carousel clipped to the group; overscroll does not chain to
// the page. Keep all / Delete all stay one nowrap unit with spaced key hints.

/** Row of event columns inside a review group. */
export function adminDupesEventRowClass(): string {
  // py-1.5 / px-0.5: overflow-x-auto computes overflow-y to auto too, which
  // clipped the focused card's orange ring at the top (and squared the radius).
  // A little pad keeps the full ring + rounded corners inside the carousel
  // clip (owner 2026-12-06).
  return (
    'flex flex-nowrap md:flex-wrap gap-2 md:gap-4 ' +
    'w-full min-w-0 max-w-full ' +
    'overflow-x-auto md:overflow-x-visible ' +
    'snap-x snap-mandatory md:snap-none ' +
    'overscroll-x-contain ' +
    'py-1.5 px-0.5'
  );
}

/**
 * One event column: half the row on phone (two fit), fixed 14rem from md up.
 * min-w-0 so the flyer card can shrink inside the half-width shell.
 * shrink-0 + snap-start keep carousel pages from collapsing on phone.
 */
export function adminDupesEventColClass(focused: boolean): string {
  const base =
    'flex flex-col items-center gap-2 md:gap-3 rounded-2xl p-1 md:p-2 ' +
    'w-[calc(50%-0.25rem)] md:w-56 min-w-0 shrink-0 snap-start';
  const ring = focused ? 'ring-2 ring-beaming-orange bg-beaming-orange/10' : '';
  return ring ? `${base} ${ring}` : base;
}

/** Width shared by the EventCard shell, keep-suggestion strip (above the
 * Keep button), and Keep button. min-w-0 lets the flyer shrink in
 * half-width phone columns so offering chips can truncate instead of
 * forcing the cell wider (LAF-205).
 */
export function adminDupesEventWidthClass(): string {
  return 'w-full md:w-56 min-w-0';
}

/** Keep-this-one control: full column width on phone, w-56 from md. */
export function adminDupesKeepButtonClass(): string {
  return (
    'py-1.5 px-2 md:py-2 md:px-4 w-full md:w-56 rounded-lg ' +
    'bg-beaming-orange text-black font-semibold disabled:opacity-50 ' +
    'text-sm md:text-base'
  );
}

/** Review group shell: tighter pad on phone so two columns fit. */
export function adminDupesGroupCardClass(isActive: boolean): string {
  // overflow-x-hidden: carousel stays inside the orange ring (LAF-200).
  // scroll-mt-2: when scrollIntoView parks a group at the top of the list
  // pane, leave room so the active ring + rounded corners are not clipped
  // (owner 2026-12-06).
  const base =
    'p-3 md:p-6 bg-stone-gray bg-opacity-20 rounded-2xl max-w-full ' +
    'overflow-x-hidden scroll-mt-2';
  const ring = isActive ? 'ring-2 ring-beaming-orange' : '';
  return ring ? `${base} ${ring}` : base;
}

/**
 * Main pane for /duplicates. Own class (not adminMainPaneClass) so mobile
 * can use pt-0 + an in-flow spacer under the fixed hide-on-scroll chrome,
 * same LAF-81 lesson as Manage Events — toggling pt-* jumps the list.
 * Desktop keeps a short md:pt-4 title band (owner 2026-12-06).
 */
export function adminDupesMainPaneClass(): string {
  return (
    'min-w-0 flex-1 h-full font-montserrat flex flex-col text-off-white ' +
    'overflow-x-hidden overflow-y-hidden ' +
    'px-4 md:px-8 pt-0 md:pt-4'
  );
}

/**
 * @deprecated Prefer adminDupesMainPaneClass(); kept so older tests that
 * imported the extra-string helper still resolve during the chrome move.
 */
export function adminDupesMainPaneExtraClass(): string {
  return 'px-4 md:px-8 md:pt-4';
}

/**
 * Duplicates page title row (title + count above the orange rule).
 * Desktop only — phone uses AdminSideBar's mobile title. pb-1.5 shortens
 * the header band (owner 2026-12-06).
 */
export function adminDupesHeaderNavClass(): string {
  return (
    'hidden md:flex border-b-4 border-beaming-orange justify-start ' +
    'items-center pb-1.5 gap-4'
  );
}

/**
 * Fixed mobile admin bar height (matches AdminSideBar h-14 / Events).
 */
export const ADMIN_DUPES_MOBILE_HEADER_PX = 56;

/**
 * Tabs + select-all band under the mobile header when both rows show.
 * Tabs ~40 + select-all ~48; spacer uses this max so the list never sits
 * under the fixed chrome. Extra air before the first group is list pad.
 */
export const ADMIN_DUPES_MOBILE_PAGE_CHROME_PX = 88;

/** Full mobile clearance: hamburger bar + page chrome (spacer height). */
export const ADMIN_DUPES_MOBILE_CHROME_PX =
  ADMIN_DUPES_MOBILE_HEADER_PX + ADMIN_DUPES_MOBILE_PAGE_CHROME_PX;

/**
 * Tabs + "Select all loaded" chrome.
 * Phone: fixed under the 56px admin bar; slides away with it on scroll-down
 * (Manage Events hide-on-scroll pattern). Desktop: static under the title
 * so select-all lives in the header band, not a list row (LAF-208).
 */
export function adminDupesChromeClass(chromeHidden: boolean): string {
  const hide = chromeHidden
    ? '-translate-y-[calc(100%+56px)] pointer-events-none'
    : 'translate-y-0';
  return (
    'fixed left-0 right-0 top-[56px] z-[35] ' +
    'box-border flex flex-col justify-center gap-2 ' +
    'px-3 py-2 bg-midnight border-b border-beaming-orange/30 ' +
    'transition-transform duration-200 ease-out ' +
    hide +
    ' ' +
    'md:static md:translate-y-0 md:pointer-events-auto ' +
    'md:px-0 md:py-0 md:mt-4 md:bg-transparent ' +
    'md:border-b-0 md:transition-none md:z-auto'
  );
}

/**
 * In-flow spacer at the top of the Duplicates scroll content (phone only).
 * Clears fixed header (56) + tabs/select-all (88). Scrolls away so chrome
 * can translate off without shrinking scrollHeight (LAF-81 / LAF-208).
 */
export function adminDupesScrollSpacerClass(): string {
  return 'md:hidden shrink-0 w-full h-[144px] pointer-events-none';
}

/**
 * Scroll body under the header chrome. Phone clearance for the fixed bar is
 * the spacer; this top pad is the visible air under tabs/select-all before
 * the first orange group. #180's pt-10 still read tight (owner screenshot
 * 2026-12-06); moving select-all into the chrome also dropped the old
 * in-list gap-8, so bump past both (pt-12 / md:pt-14) without going huge.
 */
export function adminDupesListPadClass(): string {
  return 'flex-1 w-full overflow-y-auto pt-12 md:pt-14 pb-8';
}

/** Select-all + bulk actions row inside the header chrome (only when mounted). */
export function adminDupesSelectAllRowClass(): string {
  return 'flex items-center gap-3 flex-wrap';
}

/** Group header row: title/meta may wrap; actions stay one unit. */
export function adminDupesGroupHeaderClass(): string {
  return 'flex items-center gap-3 mb-2 md:mb-3 flex-wrap';
}

/**
 * Keep all + Delete all wrapper. flex-nowrap so the pair never splits onto
 * two lines with Keep all on the right and Delete all alone below (owner
 * 2026-12-06).
 */
export function adminDupesGroupActionsClass(): string {
  return 'flex flex-nowrap items-center gap-2 shrink-0';
}

/** Keyboard hint label: two spaces before `[` (owner 2026-12-06). */
export function adminDupesKeepAllLabel(): string {
  return 'Keep all  [';
}

/** Keyboard hint label: two spaces before `]` (owner 2026-12-06). */
export function adminDupesDeleteAllLabel(): string {
  return 'Delete all  ]';
}

/**
 * Pairs / Previously flagged switch. Owner 2026-12-06: the old py-2 tabs
 * read too tall above the review list; keep single-line labels and a short
 * control so the flyers start sooner.
 */
export function adminDupesViewTabClass(active: boolean): string {
  const base =
    'py-1 px-3 text-sm leading-tight rounded-lg font-medium whitespace-nowrap';
  return active
    ? `${base} bg-beaming-orange text-black`
    : `${base} border border-stone-gray text-off-white`;
}

/** Pairs-mode keyboard review copy (shown behind the info icon). */
export function adminDupesPairsHelpText(): string {
  return (
    'The recommended listing is pre-selected. Enter keeps it and hops to the next group. ' +
    'Left/right pick a different card. Space keeps an extra (two of three). ' +
    '[ keeps all. ] deletes all (it asks first).'
  );
}

/** Flagged-mode restore copy (shown behind the info icon). */
export function adminDupesFlaggedHelpText(): string {
  return (
    'Events currently hidden as duplicates by the automatic scraper. ' +
    'If any is a real event that should be live, restore it.'
  );
}
