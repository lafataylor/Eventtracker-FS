// Event details modal layout (LAF-92, 2026-11-29).
// Three cards matching owner mockups: specs / people / tags.
// Hide empty fields; hide a whole card when it has nothing to show
// (edit mode keeps empty fields so the owner can fill them).

export const EVENT_DETAILS_CARD_CLASS =
  'w-full rounded-2xl bg-midnight px-4 py-4 flex flex-col gap-3';

export const EVENT_DETAILS_TITLE_CLASS =
  'text-[28px] leading-tight font-semibold text-off-white outline-none ' +
  'focus:bg-white focus:border-2 focus:border-solid focus:border-ocean-blue ' +
  'focus:px-2 focus:py-1 focus:rounded-md';

export const EVENT_DETAILS_PRIMARY_CLASS =
  'text-[16px] font-normal text-off-white';

export const EVENT_DETAILS_ADDRESS_CLASS =
  'text-[13px] font-normal text-stone-gray';

// 2026-11-29: equal min-width + centered label text so short pills
// (Artists / Host) match the mock's shared people-label column.
export const EVENT_DETAILS_LABEL_PILL_CLASS =
  'inline-flex items-center justify-center text-center shrink-0 ' +
  'rounded-lg bg-[#3E2D1F] min-w-[9.5rem] px-3 py-1.5 ' +
  'text-[15px] font-bold text-beaming-orange';

export const EVENT_DETAILS_LABEL_VALUE_CLASS =
  'text-[15px] font-normal text-ash-beige outline-none ' +
  'focus:bg-white focus:border-2 focus:border-solid focus:border-ocean-blue ' +
  'focus:px-2 focus:py-1 focus:rounded-md';

// 2026-11-29: people rows were left-stretched (flex-1), so Artists/Host
// sat on the left of a wide card and wrapped Host lines stayed left-heavy.
// Wrap all rows in one shrink-to-fit stack (PEOPLE_STACK) centered in the
// card so pills share a left edge; each value uses text-center + max-w so
// extra lines grow out from the middle instead of anchoring left.
export const EVENT_DETAILS_PEOPLE_STACK_CLASS =
  'flex flex-col gap-3 max-w-full items-stretch';

export const EVENT_DETAILS_LABEL_ROW_CLASS =
  'flex items-start gap-3';

export const EVENT_DETAILS_LABEL_VALUE_VIEW_CLASS =
  'text-center min-w-0 max-w-[14rem] sm:max-w-[16rem]';

// Section titles (Genres / Includes) stay left; people-card label
// pills handle their own horizontal centering via the pill class.
export const EVENT_DETAILS_SECTION_HEADING_CLASS =
  'flex items-center gap-2 text-[15px] font-semibold text-off-white';

export const EVENT_DETAILS_PILL_CLASS =
  'inline-flex items-center rounded-full bg-[#333231] ' +
  'px-3 py-1 text-[13px] font-normal text-ash-beige';

export const EVENT_DETAILS_FOOTER_CLASS =
  'text-[13px] font-normal text-stone-gray';

export const EVENT_DETAILS_COPY_CTA_CLASS =
  'w-full flex justify-center items-center gap-3 rounded-xl ' +
  'bg-beaming-orange text-slate-black border-2 border-beaming-orange-dark ' +
  'px-4 py-3.5 font-semibold hover:cursor-pointer ' +
  'hover:bg-gradient-to-r from-beaming-orange-dark to-beaming-orange-light ' +
  'self-center';

// 2026-11-29: outline CTA is content-width + centered, not full-bleed
// like Copy Event Link (owner: Original must not be as wide as Copy).
export const EVENT_DETAILS_OUTLINE_CTA_CLASS =
  'w-fit max-w-full flex justify-center items-center gap-3 rounded-xl ' +
  'border-2 border-beaming-orange bg-transparent text-beaming-orange ' +
  'px-5 py-3.5 font-semibold hover:cursor-pointer hover:bg-beaming-orange/10 ' +
  'self-center';

/** Non-empty trimmed string after stripping the alternate-value delimiter. */
export function hasDetailText(value: string | null | undefined): boolean {
  if (value == null) return false;
  const first = value.toString().split('|==|')[0].trim();
  return first.length > 0 && first !== '...' && first !== 'N/A';
}

/** Split genres / offerings into pill labels. */
export function splitDetailTags(value: string | null | undefined): string[] {
  if (!hasDetailText(value)) return [];
  const first = value!.toString().split('|==|')[0];
  return first
    .split(/[,;|/]+/)
    .map((part) => part.trim())
    .filter(Boolean);
}

export function showSpecsCard(opts: {
  isEdit: boolean;
  hasDate: boolean;
  hasTime: boolean;
  hasLocation: boolean;
  hasPrice: boolean;
  hasAge: boolean;
}): boolean {
  if (opts.isEdit) return true;
  return (
    opts.hasDate ||
    opts.hasTime ||
    opts.hasLocation ||
    opts.hasPrice ||
    opts.hasAge
  );
}

export function showPeopleCard(opts: {
  isEdit: boolean;
  hasArtist: boolean;
  hasOpener: boolean;
  hasHost: boolean;
  hasPromoter: boolean;
}): boolean {
  if (opts.isEdit) return true;
  return (
    opts.hasArtist || opts.hasOpener || opts.hasHost || opts.hasPromoter
  );
}

export function showTagsCard(opts: {
  isEdit: boolean;
  hasGenres: boolean;
  hasIncludes: boolean;
}): boolean {
  if (opts.isEdit) return true;
  return opts.hasGenres || opts.hasIncludes;
}

/** "Sunday, Nov 29, 2026" — weekday + short month for the specs card. */
export function formatDetailWeekdayDate(
  startDate: string | null | undefined,
  locale: string = 'en-US'
): string {
  if (!startDate) return '';
  const date = new Date(startDate);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleDateString(locale, {
    weekday: 'long',
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });
}

/** "5:00 PM – 11:00 PM" or a single start time. */
export function formatDetailTimeRange(
  startTime: string | null | undefined,
  endTime: string | null | undefined,
  late?: boolean
): string {
  const start = normalizeClock(startTime);
  const end = normalizeClock(endTime);
  if (start && end) return `${start} – ${end}`;
  if (start && late) return `${start} – Early morning`;
  return start || end || '';
}

function normalizeClock(time: string | null | undefined): string {
  if (!time) return '';
  const match = time.match(/(\d+):(\d+)\s*(AM|PM)/i);
  if (!match) return time.trim();
  const [, hour, minute, period] = match;
  return `${parseInt(hour, 10)}:${minute} ${period.toUpperCase()}`;
}

/** City / region line under the venue name (no street). */
export function formatDetailRegionLine(opts: {
  city?: string | null;
  state?: string | null;
  country?: string | null;
}): string {
  return [opts.city, opts.state, opts.country]
    .map((part) => (part ?? '').trim())
    .filter(Boolean)
    .join(', ');
}

/**
 * Price for the specs card. Free / 0 → "Free entry" (EN) / "Entrada libre" (ES).
 * Empty → '' so the row can hide.
 */
export function formatDetailPriceDisplay(
  price: string | null | undefined,
  opts: { currencySymbol: string; viewingLanguage?: string | null }
): string {
  if (!hasDetailText(price)) return '';
  const raw = price!.toString().split('|==|')[0].trim();
  const lower = raw.toLowerCase().replace(/\$/g, '').trim();
  if (
    lower === 'free' ||
    lower === 'gratis' ||
    lower === '0' ||
    lower === '0.00' ||
    lower === 'free entry' ||
    lower === 'entrada libre'
  ) {
    return opts.viewingLanguage === 'es' ? 'Entrada libre' : 'Free entry';
  }
  if (!isNaN(parseFloat(raw))) {
    const amount = raw.replace(/\$/g, '').trim();
    return `${opts.currencySymbol}${amount}`;
  }
  if (opts.viewingLanguage === 'es') {
    return raw.replace(/\$/g, opts.currencySymbol + ' ').trim();
  }
  return raw.trim();
}

export function formatDetailAgeDisplay(opts: {
  ageBarrier?: string | null;
  isAgeRestricted?: boolean;
  viewingLanguage?: string | null;
}): string {
  if (hasDetailText(opts.ageBarrier)) {
    return opts.ageBarrier!.toString().split('|==|')[0].trim();
  }
  if (opts.isAgeRestricted) {
    return opts.viewingLanguage === 'es' ? '21+ solo' : '21+ only';
  }
  return '';
}

export function viewOriginalPostLabel(
  viewingLanguage: string | null | undefined
): string {
  return viewingLanguage === 'es' ? 'Ver publicación original' : 'View Original Post';
}

export function postedByLabel(
  viewingLanguage: string | null | undefined
): string {
  return viewingLanguage === 'es' ? 'Publicado por' : 'Posted by';
}

export function suggestEditLabel(
  viewingLanguage: string | null | undefined
): string {
  return viewingLanguage === 'es' ? 'Sugerir una edición' : 'Suggest an edit';
}
