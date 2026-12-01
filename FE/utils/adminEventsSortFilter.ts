// Admin Events sort/filter mobile layout (owner 2026-11-29).
// SortOverlay used lg:bg-slate-black + lg:absolute only — on phone the
// options were bare mist-white labels with no menu panel, floating over
// the orange All Events bar. Filters sheet used grid-cols-2 which cramped
// Event Date / is / date, and the calendar shortcuts (THIS WEEK) collided
// with "+ Add more filters". Desktop (lg+) keeps the existing dropdown look.

export type SortOverlayLayout = 'popover' | 'inline';

/**
 * Opaque sort menu panel.
 * `popover` — absolute under the Sort button (admin Events toolbar + desktop).
 * `inline` — full-width block inside a vertical filter sheet (DashboardFilter).
 */
export function sortOverlayPanelClass(
  layout: SortOverlayLayout = 'popover'
): string {
  const panel =
    'bg-slate-black text-mist-white ' +
    'shadow-[0px_5.30739px_5.30739px_rgba(0,0,0,0.25)] shadow-transparent-black ' +
    'rounded-lg p-4 flex flex-col gap-4';
  if (layout === 'inline') {
    return panel + ' relative w-full z-[10]';
  }
  // z-40 clears the dense mobile toolbar (z-[35]).
  return panel + ' absolute right-0 top-12 min-w-[16rem] z-40';
}

/** Fixed full-height Filters sheet on phone; absolute dropdown on desktop. */
export function adminFilterSheetClass(): string {
  return (
    'w-full lg:w-auto h-[95vh] lg:h-auto bg-charcoal-gray filter ' +
    'shadow-[0px_5.30739px_5.30739px_rgba(0,0,0,0.25)] shadow-transparent-black ' +
    'rounded-lg fixed lg:absolute right-0 top-[5vh] lg:top-16 ' +
    'p-6 px-6 lg:px-8 flex flex-col gap-4 z-40 ' +
    'overflow-auto lg:overflow-visible'
  );
}

/** One filter rule card: stack on phone, 3-col grid from lg. */
export function adminFilterRowClass(): string {
  return (
    'flex flex-col gap-3 bg-white p-4 rounded-xl ' +
    'lg:grid lg:grid-cols-[auto_1fr_auto] lg:items-center lg:gap-5 ' +
    'lg:p-0 lg:rounded-none lg:bg-[#FFFFFF00]'
  );
}

/** Type / condition / value controls inside a filter row. */
export function adminFilterFieldsClass(): string {
  return (
    'flex flex-col gap-3 w-full ' +
    'lg:flex lg:flex-row lg:justify-evenly lg:items-center lg:gap-3 lg:relative'
  );
}

/** Date input wrap: full width on phone so the calendar can anchor under it. */
export function adminDateFieldWrapClass(): string {
  return 'date_field relative w-full lg:w-fit';
}

/** Calendar popover under the date input — opaque panel, phone left-aligned. */
export function adminDateFieldCalendarClass(): string {
  return (
    'absolute left-0 right-0 lg:left-auto lg:right-0 top-11 z-20 ' +
    'bg-slate-black rounded-lg p-2 ' +
    'shadow-[0px_5px_5px_rgba(0,0,0,0.25)] shadow-transparent-black ' +
    'min-w-[16rem] max-w-[20rem]'
  );
}

/** Today / Tomorrow / This Week — wrap so pills do not collide with Add Filters. */
export function adminDateFieldShortcutsClass(): string {
  return 'flex flex-row flex-wrap gap-2 mb-2';
}

/** Remove-filter X: dark on the white phone card, white on desktop. */
export function adminFilterRemoveIconClass(): string {
  return 'w-5 h-5 cursor-pointer text-slate-black lg:text-white';
}

/** "+ Add more filters" stays below the rule cards, clear of the calendar. */
export function adminFilterAddLinkClass(): string {
  return 'w-fit shrink-0 mt-2 text-white text-sm hover:cursor-pointer';
}

/**
 * Event Location value suggestions list.
 * Was `bg-main-filter_input_bg` (not in the Tailwind theme) so the list was
 * transparent and "+ Add more filters" showed through (owner screenshot
 * 2026-11-30). Match the value input / Select menus: opaque midnight.
 */
export function adminLocationSuggestionsClass(): string {
  return (
    'absolute z-10 top-[3em] left-0 w-full max-h-48 overflow-y-auto ' +
    'bg-midnight text-mist-white border border-slate-gray rounded-md shadow-lg'
  );
}

/** One suggestion row — hover readable on midnight, not light gray. */
export function adminLocationSuggestionItemClass(): string {
  return 'px-3 py-2 text-sm text-mist-white cursor-pointer hover:bg-slate-black';
}
