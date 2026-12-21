// Event details modal layout (LAF-92, 2026-11-29).
// Three cards matching owner mockups: specs / people / tags.
// Hide empty fields; hide a whole card when it has nothing to show
// (edit mode keeps empty fields so the owner can fill them).

// LAF-108: same rule as utils/offeringTags.ts (inlined — node:test cannot
// resolve extensionless sibling imports; tsc rejects a .ts extension).
const TICKET_OFFERING_TAGS = new Set(['ticket', 'tickets']);
function filterOfferingTags(tags: string[]): string[] {
  return tags.filter(
    (tag) => !TICKET_OFFERING_TAGS.has(tag.trim().toLowerCase())
  );
}

export const EVENT_DETAILS_CARD_CLASS =
  'w-full rounded-2xl bg-midnight px-4 py-4 flex flex-col gap-3';

export const EVENT_DETAILS_TITLE_CLASS =
  'text-[28px] leading-tight font-semibold text-off-white outline-none ' +
  'focus:bg-white focus:border-2 focus:border-solid focus:border-ocean-blue ' +
  'focus:px-2 focus:py-1 focus:rounded-md';

export const EVENT_DETAILS_PRIMARY_CLASS =
  'text-[16px] font-normal text-off-white';

// 2026-11-29: light-beige reads clearer than stone-gray for location
// subtext / footer muted copy (owner polish2 screenshot).
export const EVENT_DETAILS_ADDRESS_CLASS =
  'text-[13px] font-normal text-light-beige';

// 2026-11-29: people labels are a shared 32% column, 13px semibold,
// text centered in the badge (owner people-card-compact screenshot).
// 2026-11-29: slightly less round than before (lg → md) so people
// labels feel less button-like; cards/buttons keep existing radii.
export const EVENT_DETAILS_LABEL_PILL_CLASS =
  'inline-flex items-center justify-center text-center shrink-0 ' +
  'rounded-md bg-[#3E2D1F] w-[32%] px-2 py-1.5 ' +
  'text-[13px] font-semibold text-beaming-orange';

export const EVENT_DETAILS_LABEL_VALUE_CLASS =
  'text-[15px] font-normal text-ash-beige outline-none ' +
  'focus:bg-white focus:border-2 focus:border-solid focus:border-ocean-blue ' +
  'focus:px-2 focus:py-1 focus:rounded-md';

// People card: tighter rows + subtle dividers (not the shared gap-3 card).
// items-center keeps multi-line Host values growing from the pill middle
// (same intent as the earlier LABEL_ROW items-center fix).
// 2026-11-29: slightly tighter vertical pad than the first compact pass.
export const EVENT_DETAILS_PEOPLE_CARD_CLASS =
  'w-full rounded-2xl bg-midnight px-4 py-1.5 flex flex-col ' +
  'divide-y divide-white/10';

// items-center on the row + value that stretches and flex-centers its
// text so single-line values sit mid-badge (owner: values looked top-heavy).
export const EVENT_DETAILS_PEOPLE_ROW_CLASS =
  'flex items-center gap-3 py-2';

export const EVENT_DETAILS_PEOPLE_VALUE_CLASS =
  EVENT_DETAILS_LABEL_VALUE_CLASS +
  ' flex items-center self-stretch leading-snug';

// LAF-167 (2026-12-04): Artists render as many flex children (one per
// linked name). Without wrap they squeeze into overlapping columns;
// Host stays a single text node so it never hit this. Keep people-card
// plain text (not genre chips) — wrap + gap, commas stay with each name.
export const EVENT_DETAILS_ARTIST_NAMES_CLASS =
  'flex-1 min-w-0 flex-wrap gap-x-1.5 gap-y-1';

// Section titles (Genres / Includes) stay left; people-card label
// pills handle their own horizontal centering via the pill class.
// 2026-11-29: medium weight for Genres / Includes (not semibold).
export const EVENT_DETAILS_SECTION_HEADING_CLASS =
  'flex items-center gap-2 text-[15px] font-medium text-off-white';

// LAF-158: same Tag rectangles as list-view chips (not rounded-full pills).
// String duplicated from listChipStyles.ts — node:test cannot resolve
// extensionless sibling imports; tsc rejects a .ts extension. Tests assert
// EVENT_DETAILS_PILL_CLASS === DESKTOP_LIST_CHIP_CLASS.
// LAF-205: keep in lockstep with listChipStyles truncate/max-w-full.
export const EVENT_DETAILS_PILL_CLASS =
  'text-[11px] text-mist-white bg-[#353432] rounded-md px-2.5 py-[3px] whitespace-nowrap min-w-0 max-w-full truncate';

export const EVENT_DETAILS_FOOTER_CLASS =
  'text-[13px] font-normal text-light-beige';

// 2026-11-29: no border on Copy (owner spacing polish).
export const EVENT_DETAILS_COPY_CTA_CLASS =
  'w-full flex justify-center items-center gap-3 rounded-xl ' +
  'bg-beaming-orange text-slate-black border-0 ' +
  'px-4 py-3.5 font-semibold hover:cursor-pointer ' +
  'hover:bg-gradient-to-r from-beaming-orange-dark to-beaming-orange-light ' +
  'self-center';

// 2026-11-29: darker midnight fill (was charcoal); still content-width.
export const EVENT_DETAILS_OUTLINE_CTA_CLASS =
  'w-fit max-w-full flex justify-center items-center gap-2 rounded-xl ' +
  'bg-midnight text-beaming-orange border-0 ' +
  'px-4 py-2.5 text-sm font-semibold hover:cursor-pointer ' +
  'hover:bg-midnight-dark self-center';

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

/** Offering pills only — drops ticket/tickets so old rows clean up on display (LAF-108). */
export function splitOfferingDetailTags(
  value: string | null | undefined
): string[] {
  return filterOfferingTags(splitDetailTags(value));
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

/** "5:00 PM – 11:00 PM", "6:00 PM & 9:00 PM", or a single start time. */
export function formatDetailTimeRange(
  startTime: string | null | undefined,
  endTime: string | null | undefined,
  late?: boolean,
  secondStartTime?: string | null
): string {
  const start = normalizeClock(startTime);
  const second = normalizeClock(secondStartTime);
  const end = normalizeClock(endTime);
  // Two showtimes stay starts (owner 2026-12-20). Do not draw the later
  // clock as a finish, even if an older row stored it in end_time.
  if (start && second && start !== second) return `${start} & ${second}`;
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

// Public share page — same host path Copy Event Link uses.
export function eventPublicShareUrl(eventId: number | string): string {
  return `https://lafaslist.com/event/share/${eventId}/`;
}

// Admin "visit original": Instagram post when we have one, else the public
// share URL so editors always have somewhere to open. 2026-11-30 LAF-112.
export function eventVisitOriginalUrl(opts: {
  orig_link?: string | null;
  id?: number | string | null;
}): string | null {
  const orig = (opts.orig_link || '').trim();
  if (orig) return orig;
  if (opts.id != null && String(opts.id).trim() !== '') {
    return eventPublicShareUrl(opts.id);
  }
  return null;
}

export function eventVisitOriginalLabel(
  viewingLanguage: string | null | undefined,
  opts: { hasOrigLink: boolean }
): string {
  if (opts.hasOrigLink) return viewOriginalPostLabel(viewingLanguage);
  return viewingLanguage === 'es' ? 'Ver evento público' : 'View Public Event';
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
