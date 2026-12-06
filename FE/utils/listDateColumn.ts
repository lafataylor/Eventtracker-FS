// Mobile list date column chrome (LAF-196 / owner "Grouped date" mock).
// Weekday + large day + orange month stay a tight visual unit; start time
// under that stack matches weekday typeface; heart keeps a comfortable gap.
// Weekday and month share size + letter-spacing so they read as one pair.

const EN_DASH = '\u2013';

/** True when a stacked label is a multi-day en-dash span (SAT–SUN / NOV–DEC). */
export function mobileListDateIsSpan(label: string | null | undefined) {
  return Boolean(label && label.includes(EN_DASH));
}

/**
 * Shared size + tracking for weekday and month.
 * Spans shrink so THU–SUN / NOV–DEC stay one line in w-10 (LAF-80).
 * Single-day uses 10px / 0.14em for both so width + tracking match.
 */
export function mobileListDateLabelSizeClass(isSpan: boolean): string {
  return isSpan
    ? 'text-[8px] tracking-normal'
    : 'text-[10px] tracking-[0.14em]';
}

export function mobileListDateWeekdayClass(isSpan: boolean): string {
  return (
    'text-mist-white/50 leading-none whitespace-nowrap ' +
    mobileListDateLabelSizeClass(isSpan)
  );
}

export function mobileListDateDayClass(isSpan: boolean): string {
  return (
    'font-semibold text-mist-white leading-none mt-[3px] whitespace-nowrap ' +
    (isSpan ? 'text-[12px]' : 'text-[22px]')
  );
}

export function mobileListDateMonthClass(isSpan: boolean): string {
  return (
    'font-semibold text-beaming-orange leading-none mt-[3px] whitespace-nowrap ' +
    mobileListDateLabelSizeClass(isSpan)
  );
}

/**
 * Start under the date stack: same size, weight, color, and tracking as the
 * single-day weekday. Slightly more space than the tight day/month gaps.
 */
export function mobileListDateStartTimeClass(): string {
  return (
    'text-[10px] tracking-[0.14em] leading-none text-mist-white/50 ' +
    'mt-1.5 whitespace-nowrap'
  );
}

/** Comfortable gap above the orange heart outline. */
export function mobileListDateHeartWrapClass(): string {
  return (
    'relative z-10 mt-2 flex h-6 w-6 items-center justify-center ' +
    'pointer-events-auto cursor-pointer'
  );
}
