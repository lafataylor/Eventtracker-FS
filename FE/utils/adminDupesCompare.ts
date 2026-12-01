// Mobile side-by-side for admin /duplicates comparison (owner 2026-11-30).
// Desktop keeps the existing w-56 flyer columns. On phone (~390px) fixed
// w-56 + flex-wrap stacked the two events full-width; half-width columns
// (minus half of gap-2) let a pair sit side-by-side without changing the
// EventCard, colors, or review actions.

/** Row of event columns inside a review group. */
export function adminDupesEventRowClass(): string {
  return 'flex flex-wrap gap-2 md:gap-4';
}

/**
 * One event column: half the row on phone (two fit), fixed 14rem from md up.
 * min-w-0 so the flyer card can shrink inside the half-width shell.
 */
export function adminDupesEventColClass(focused: boolean): string {
  const base =
    'flex flex-col items-center gap-2 md:gap-3 rounded-2xl p-1 md:p-2 ' +
    'w-[calc(50%-0.25rem)] md:w-56 min-w-0';
  const ring = focused ? 'ring-2 ring-beaming-orange bg-beaming-orange/10' : '';
  return ring ? `${base} ${ring}` : base;
}

/** Width shared by the "More text" strip, EventCard shell, and Keep button. */
export function adminDupesEventWidthClass(): string {
  return 'w-full md:w-56';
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
  const base = 'p-3 md:p-6 bg-stone-gray bg-opacity-20 rounded-2xl';
  const ring = isActive ? 'ring-2 ring-beaming-orange' : '';
  return ring ? `${base} ${ring}` : base;
}
