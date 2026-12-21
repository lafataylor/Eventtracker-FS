// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  EVENT_DETAILS_ADDRESS_CLASS,
  EVENT_DETAILS_CARD_CLASS,
  EVENT_DETAILS_COPY_CTA_CLASS,
  EVENT_DETAILS_FOOTER_CLASS,
  EVENT_DETAILS_LABEL_PILL_CLASS,
  EVENT_DETAILS_LABEL_VALUE_CLASS,
  EVENT_DETAILS_OUTLINE_CTA_CLASS,
  EVENT_DETAILS_ARTIST_NAMES_CLASS,
  EVENT_DETAILS_PEOPLE_CARD_CLASS,
  EVENT_DETAILS_PEOPLE_ROW_CLASS,
  EVENT_DETAILS_PEOPLE_VALUE_CLASS,
  EVENT_DETAILS_PILL_CLASS,
  EVENT_DETAILS_SECTION_HEADING_CLASS,
  formatDetailAgeDisplay,
  formatDetailPriceDisplay,
  formatDetailRegionLine,
  formatDetailTimeRange,
  formatDetailWeekdayDate,
  hasDetailText,
  showPeopleCard,
  showSpecsCard,
  showTagsCard,
  splitDetailTags,
  splitOfferingDetailTags,
  eventPublicShareUrl,
  eventVisitOriginalLabel,
  eventVisitOriginalUrl,
  suggestEditLabel,
  viewOriginalPostLabel,
} from './eventDetailsLayout.ts';

const here = dirname(fileURLToPath(import.meta.url));
const eventDetailsSrc = readFileSync(
  join(here, '../components/Dashboard/EventDetails.tsx'),
  'utf8'
);

test('hasDetailText treats empty / placeholder as missing', () => {
  assert.equal(hasDetailText(null), false);
  assert.equal(hasDetailText(''), false);
  assert.equal(hasDetailText('   '), false);
  assert.equal(hasDetailText('...'), false);
  assert.equal(hasDetailText('N/A'), false);
  assert.equal(hasDetailText('House'), true);
  assert.equal(hasDetailText('House|==|Alt'), true);
});

test('splitDetailTags splits commas and drops empties', () => {
  assert.deepEqual(splitDetailTags('House, Disco, Afro House'), [
    'House',
    'Disco',
    'Afro House',
  ]);
  assert.deepEqual(splitDetailTags(null), []);
  assert.deepEqual(splitDetailTags('Food|==|Other'), ['Food']);
});

test('splitOfferingDetailTags drops ticket/tickets from offering pills', () => {
  assert.deepEqual(
    splitOfferingDetailTags('DJ Set, Tickets, Open Bar, ticket'),
    ['DJ Set', 'Open Bar']
  );
  assert.deepEqual(splitOfferingDetailTags('Tickets'), []);
  assert.deepEqual(splitOfferingDetailTags(null), []);
});

test('cards hide when every field is empty (view mode)', () => {
  assert.equal(
    showSpecsCard({
      isEdit: false,
      hasDate: false,
      hasTime: false,
      hasLocation: false,
      hasPrice: false,
      hasAge: false,
    }),
    false
  );
  assert.equal(
    showPeopleCard({
      isEdit: false,
      hasArtist: false,
      hasOpener: false,
      hasHost: false,
      hasPromoter: false,
    }),
    false
  );
  assert.equal(
    showTagsCard({ isEdit: false, hasGenres: false, hasIncludes: false }),
    false
  );
});

test('cards always show in edit mode', () => {
  assert.equal(
    showSpecsCard({
      isEdit: true,
      hasDate: false,
      hasTime: false,
      hasLocation: false,
      hasPrice: false,
      hasAge: false,
    }),
    true
  );
  assert.equal(
    showPeopleCard({
      isEdit: true,
      hasArtist: false,
      hasOpener: false,
      hasHost: false,
      hasPromoter: false,
    }),
    true
  );
  assert.equal(
    showTagsCard({ isEdit: true, hasGenres: false, hasIncludes: false }),
    true
  );
});

test('formatDetailWeekdayDate includes weekday', () => {
  const formatted = formatDetailWeekdayDate('2026-11-29T12:00:00');
  assert.match(formatted, /Nov/);
  assert.match(formatted, /29/);
  assert.match(formatted, /2026/);
  assert.match(formatted, /Sunday|Sun/);
});

test('formatDetailTimeRange joins start and end with an en dash', () => {
  assert.equal(
    formatDetailTimeRange('5:00 PM', '11:00 PM'),
    '5:00 PM – 11:00 PM'
  );
  assert.equal(formatDetailTimeRange('5:00 PM', null), '5:00 PM');
  assert.equal(
    formatDetailTimeRange('11:00 PM', null, true),
    '11:00 PM – Early morning'
  );
});

test('formatDetailTimeRange shows both start times with an ampersand', () => {
  // Owner 2026-12-20: 105301 is 6:00 PM and 9:00 PM, not a start–end range.
  assert.equal(
    formatDetailTimeRange('6:00 PM', null, false, '9:00 PM'),
    '6:00 PM & 9:00 PM'
  );
  assert.equal(
    formatDetailTimeRange('6:00 PM', '11:00 PM', false, '9:00 PM'),
    '6:00 PM & 9:00 PM'
  );
  assert.doesNotMatch(
    formatDetailTimeRange('6:00 PM', null, false, '9:00 PM'),
    /–/
  );
});

test('formatDetailRegionLine joins city/state/country', () => {
  assert.equal(
    formatDetailRegionLine({
      city: 'Uluwatu',
      state: 'Bali',
      country: 'Indonesia',
    }),
    'Uluwatu, Bali, Indonesia'
  );
  assert.equal(formatDetailRegionLine({ city: null, state: '', country: null }), '');
});

test('formatDetailPriceDisplay maps free to Free entry', () => {
  assert.equal(
    formatDetailPriceDisplay('Free', { currencySymbol: '$' }),
    'Free entry'
  );
  assert.equal(
    formatDetailPriceDisplay('0', {
      currencySymbol: 'MXN',
      viewingLanguage: 'es',
    }),
    'Entrada libre'
  );
  assert.equal(
    formatDetailPriceDisplay('25', { currencySymbol: '$' }),
    '$25'
  );
  assert.equal(formatDetailPriceDisplay(null, { currencySymbol: '$' }), '');
});

test('formatDetailAgeDisplay prefers age_barrier then 21+', () => {
  assert.equal(
    formatDetailAgeDisplay({ ageBarrier: '18+', isAgeRestricted: true }),
    '18+'
  );
  assert.equal(
    formatDetailAgeDisplay({ isAgeRestricted: true }),
    '21+ only'
  );
  assert.equal(formatDetailAgeDisplay({}), '');
});

test('bilingual CTA / footer labels', () => {
  assert.equal(viewOriginalPostLabel('en'), 'View Original Post');
  assert.match(viewOriginalPostLabel('es'), /publicación/i);
  assert.equal(suggestEditLabel('en'), 'Suggest an edit');
});

// 2026-11-30 LAF-112: admin visit-original prefers Instagram, else share URL.
test('eventVisitOriginalUrl prefers orig_link, else public share URL', () => {
  assert.equal(
    eventVisitOriginalUrl({
      orig_link: 'https://www.instagram.com/p/ABC/',
      id: 42,
    }),
    'https://www.instagram.com/p/ABC/'
  );
  assert.equal(
    eventVisitOriginalUrl({ orig_link: '  ', id: 42 }),
    eventPublicShareUrl(42)
  );
  assert.equal(
    eventVisitOriginalUrl({ orig_link: null, id: 99 }),
    'https://lafaslist.com/event/share/99/'
  );
  assert.equal(eventVisitOriginalUrl({ orig_link: null, id: null }), null);
  assert.equal(eventPublicShareUrl(7), 'https://lafaslist.com/event/share/7/');
});

test('eventVisitOriginalLabel matches public copy when orig_link exists', () => {
  assert.equal(
    eventVisitOriginalLabel('en', { hasOrigLink: true }),
    'View Original Post'
  );
  assert.match(
    eventVisitOriginalLabel('es', { hasOrigLink: true }),
    /publicación/i
  );
  assert.equal(
    eventVisitOriginalLabel('en', { hasOrigLink: false }),
    'View Public Event'
  );
  assert.match(
    eventVisitOriginalLabel('es', { hasOrigLink: false }),
    /público/i
  );
});

test('Duplicates review reuses the public sheet and adds Save and Delete at the bottom', () => {
  // LAF-271: public CTAs (Copy Event Link, Posted by, Suggest an edit)
  // stay on the !isEdit path. Save/Delete sit after that footer when
  // adminActions is set, so the sheet still looks like the city-page detail.
  assert.match(eventDetailsSrc, /adminActions/);
  assert.match(
    eventDetailsSrc,
    /!isEdit\s*&&\s*adminActions\s*&&\s*\([\s\S]*?Save Event[\s\S]*?Delete Event/
  );
  const publicFooter = eventDetailsSrc.search(/postedByLabel/);
  const reviewActions = eventDetailsSrc.search(
    /!isEdit\s*&&\s*adminActions\s*&&/
  );
  assert.ok(publicFooter >= 0, 'expected public posted-by footer');
  assert.ok(
    reviewActions > publicFooter,
    'Save and Delete must sit after the public footer'
  );
  assert.match(eventDetailsSrc, /copyEventLinkLabel/);
  assert.match(eventDetailsSrc, /postedByLabel/);
});

test('admin edit mode wires visit-original CTA; public still gates on orig_link', () => {
  assert.match(eventDetailsSrc, /eventVisitOriginalUrl/);
  assert.match(eventDetailsSrc, /eventVisitOriginalLabel/);
  assert.match(eventDetailsSrc, /adminVisitUrl/);
  // Admin Save block includes the visit CTA (isEdit branch).
  assert.match(
    eventDetailsSrc,
    /isEdit\s*&&\s*\([\s\S]*?adminVisitUrl[\s\S]*?Save Event/
  );
  // Public CTA block still only shows Original Post when orig_link is set.
  assert.match(
    eventDetailsSrc,
    /!isEdit\s*&&\s*\([\s\S]*?orig_link\s*\?[\s\S]*?viewOriginalPostLabel/
  );
});

test('EventDetails clock row includes the second start time', () => {
  assert.match(
    eventDetailsSrc,
    /formatDetailTimeRange\(\s*eventDetailsDialog\.event\.start_time,\s*eventDetailsDialog\.event\.end_time,\s*eventDetailsDialog\.event\.late,\s*eventDetailsDialog\.event\.second_start_time/
  );
});

test('EventDetails uses three cards, new CTAs, and hide-empty helpers', () => {
  assert.match(eventDetailsSrc, /showSpecsCard/);
  assert.match(eventDetailsSrc, /showPeopleCard/);
  assert.match(eventDetailsSrc, /showTagsCard/);
  assert.match(eventDetailsSrc, /EVENT_DETAILS_CARD_CLASS/);
  assert.match(eventDetailsSrc, /EVENT_DETAILS_PEOPLE_CARD_CLASS/);
  assert.match(eventDetailsSrc, /viewOriginalPostLabel/);
  assert.match(eventDetailsSrc, /postedByLabel/);
  assert.match(eventDetailsSrc, /suggestEditLabel/);
  assert.match(eventDetailsSrc, /EVENT_DETAILS_COPY_CTA_CLASS/);
  assert.match(eventDetailsSrc, /EVENT_DETAILS_OUTLINE_CTA_CLASS/);
  // Specs + tags share CARD; people has its own compact shell.
  const cardUses = eventDetailsSrc.match(/EVENT_DETAILS_CARD_CLASS/g) || [];
  assert.ok(cardUses.length >= 3, 'expected import + specs + tags card uses');
  // No purple AI-default classes.
  assert.doesNotMatch(eventDetailsSrc, /purple|indigo|violet/i);
});

test('layout class tokens match mock typography sizes', () => {
  assert.match(EVENT_DETAILS_CARD_CLASS, /bg-midnight/);
  assert.match(EVENT_DETAILS_COPY_CTA_CLASS, /bg-beaming-orange/);
  assert.match(EVENT_DETAILS_COPY_CTA_CLASS, /font-semibold/);
  // Darker than charcoal: midnight from the existing palette.
  assert.match(EVENT_DETAILS_OUTLINE_CTA_CLASS, /bg-midnight/);
  assert.doesNotMatch(EVENT_DETAILS_OUTLINE_CTA_CLASS, /charcoal-gray/);
  assert.match(EVENT_DETAILS_OUTLINE_CTA_CLASS, /border-0/);
  assert.doesNotMatch(EVENT_DETAILS_OUTLINE_CTA_CLASS, /border-beaming-orange/);
});

test('Copy CTA has no border', () => {
  assert.match(EVENT_DETAILS_COPY_CTA_CLASS, /border-0/);
  assert.doesNotMatch(EVENT_DETAILS_COPY_CTA_CLASS, /border-2/);
  assert.doesNotMatch(EVENT_DETAILS_COPY_CTA_CLASS, /border-beaming-orange/);
});

test('Copy CTA is full width; Original Post is narrower (w-fit) midnight', () => {
  assert.match(EVENT_DETAILS_COPY_CTA_CLASS, /(^|\s)w-full(\s|$)/);
  assert.match(EVENT_DETAILS_OUTLINE_CTA_CLASS, /(^|\s)w-fit(\s|$)/);
  // max-w-full is fine; bare w-full would make it as wide as Copy.
  assert.doesNotMatch(EVENT_DETAILS_OUTLINE_CTA_CLASS, /(^|\s)w-full(\s|$)/);
  // Smaller than Copy: tighter padding + text-sm.
  assert.match(EVENT_DETAILS_OUTLINE_CTA_CLASS, /py-2\.5/);
  assert.match(EVENT_DETAILS_OUTLINE_CTA_CLASS, /(^|\s)text-sm(\s|$)/);
});

test('Genres / Includes headings use medium weight', () => {
  assert.match(EVENT_DETAILS_SECTION_HEADING_CLASS, /font-medium/);
  assert.doesNotMatch(EVENT_DETAILS_SECTION_HEADING_CLASS, /font-semibold|font-bold/);
});

test('cards and buttons keep existing radii; people labels slightly less round', () => {
  assert.match(EVENT_DETAILS_CARD_CLASS, /rounded-2xl/);
  assert.match(EVENT_DETAILS_PEOPLE_CARD_CLASS, /rounded-2xl/);
  assert.match(EVENT_DETAILS_COPY_CTA_CLASS, /rounded-xl/);
  assert.match(EVENT_DETAILS_OUTLINE_CTA_CLASS, /rounded-xl/);
  // Contributor labels only: lg → md so they feel less button-like.
  assert.match(EVENT_DETAILS_LABEL_PILL_CLASS, /rounded-md/);
  assert.doesNotMatch(EVENT_DETAILS_LABEL_PILL_CLASS, /rounded-lg/);
  // LAF-158: match list Tag rectangles (rounded-md), not rounded-full pills.
  assert.match(EVENT_DETAILS_PILL_CLASS, /rounded-md/);
  assert.doesNotMatch(EVENT_DETAILS_PILL_CLASS, /rounded-full/);
});

test('detail tag chips use the same class string as list-view chips', async () => {
  const { DESKTOP_LIST_CHIP_CLASS } = await import('./listChipStyles.ts');
  assert.equal(EVENT_DETAILS_PILL_CLASS, DESKTOP_LIST_CHIP_CLASS);
});

test('flyer card sparkle row renders genre+offering Tag chips, not plain text', () => {
  const eventCardSrc = readFileSync(
    join(here, '../components/Dashboard/EventCard.tsx'),
    'utf8'
  );
  assert.match(eventCardSrc, /buildGenreOfferingChips/);
  assert.match(eventCardSrc, /flyerTagChips/);
  assert.match(eventCardSrc, /ListOfferingChip/);
  // The expanded-card sparkle row must map chips, not dump getGenreOrOffering text.
  assert.match(
    eventCardSrc,
    /flyerTagChips\.map\(\(chip, i\) => \(\s*<ListOfferingChip/
  );
  assert.doesNotMatch(
    eventCardSrc,
    /formatProperty\(getGenreOrOffering\(event\)\)/
  );
});

test('flyer sparkle chip row clips/truncates inside narrow cards (LAF-205)', () => {
  const eventCardSrc = readFileSync(
    join(here, '../components/Dashboard/EventCard.tsx'),
    'utf8'
  );
  // Offering chips must not paint past half-width duplicate-review cells.
  assert.match(
    eventCardSrc,
    /min-w-0 overflow-hidden flex flex-wrap items-center gap-x-1\.5 gap-y-1/
  );
});

test('muted location + footer use lightened light-beige (not stone-gray)', () => {
  assert.match(EVENT_DETAILS_ADDRESS_CLASS, /text-light-beige/);
  assert.match(EVENT_DETAILS_FOOTER_CLASS, /text-light-beige/);
  assert.doesNotMatch(EVENT_DETAILS_ADDRESS_CLASS, /stone-gray/);
  assert.doesNotMatch(EVENT_DETAILS_FOOTER_CLASS, /stone-gray/);
});

test('EventDetails only links venue when map destination exists', () => {
  // Club Harlem name-only: no empty Google Maps search from address join.
  assert.match(eventDetailsSrc, /venueHasMapLinkDestination/);
  assert.match(eventDetailsSrc, /venueMapLinkQuery/);
  assert.match(eventDetailsSrc, /canOpenVenueMap/);
  assert.match(
    eventDetailsSrc,
    /canOpenVenueMap\s*\?\s*' hover:underline/
  );
  assert.match(
    eventDetailsSrc,
    /if \(!isEdit && canOpenVenueMap\) openMap\(\)/
  );
});

test('EventDetails uses outline-style pin + Instagram icons', () => {
  assert.match(eventDetailsSrc, /FiMapPin/);
  assert.match(eventDetailsSrc, /RiInstagramLine/);
  assert.match(eventDetailsSrc, /FaRegCalendar/);
  assert.match(eventDetailsSrc, /FiLink/);
  assert.match(eventDetailsSrc, /FiExternalLink/);
  assert.match(eventDetailsSrc, /RiEdit2Line/);
  assert.doesNotMatch(eventDetailsSrc, /FaLocationDot/);
  assert.doesNotMatch(eventDetailsSrc, /FaInstagram/);
  assert.match(eventDetailsSrc, /text-light-beige/);
  assert.match(
    eventDetailsSrc,
    /<span className="font-semibold">\s*\{copyEventLinkLabel/
  );
});

test('people-card labels are 32% wide, 13px semibold, centered', () => {
  assert.match(EVENT_DETAILS_LABEL_PILL_CLASS, /justify-center/);
  assert.match(EVENT_DETAILS_LABEL_PILL_CLASS, /text-center/);
  assert.match(EVENT_DETAILS_LABEL_PILL_CLASS, /w-\[32%\]/);
  assert.match(EVENT_DETAILS_LABEL_PILL_CLASS, /text-\[13px\]/);
  assert.match(EVENT_DETAILS_LABEL_PILL_CLASS, /font-semibold/);
  assert.doesNotMatch(EVENT_DETAILS_LABEL_PILL_CLASS, /min-w-\[9\.5rem\]/);
  assert.doesNotMatch(EVENT_DETAILS_LABEL_PILL_CLASS, /font-bold/);
});

test('people-card values stay 15px regular', () => {
  assert.match(EVENT_DETAILS_LABEL_VALUE_CLASS, /text-\[15px\]/);
  assert.match(EVENT_DETAILS_LABEL_VALUE_CLASS, /font-normal/);
});

test('people card is compact with subtle row dividers', () => {
  assert.match(EVENT_DETAILS_PEOPLE_CARD_CLASS, /divide-y/);
  assert.match(EVENT_DETAILS_PEOPLE_CARD_CLASS, /divide-white\/10/);
  // Spacing polish: slightly tighter than the first compact pass.
  assert.match(EVENT_DETAILS_PEOPLE_CARD_CLASS, /py-1\.5/);
  assert.match(EVENT_DETAILS_PEOPLE_ROW_CLASS, /(^|\s)py-2(\s|$)/);
  assert.doesNotMatch(EVENT_DETAILS_PEOPLE_ROW_CLASS, /py-2\.5/);
  assert.match(EVENT_DETAILS_PEOPLE_ROW_CLASS, /items-center/);
  assert.match(eventDetailsSrc, /EVENT_DETAILS_PEOPLE_CARD_CLASS/);
  assert.match(eventDetailsSrc, /EVENT_DETAILS_PEOPLE_ROW_CLASS/);
  // Specs/tags still use the shared card; people does not.
  const peopleCardUses =
    eventDetailsSrc.match(/EVENT_DETAILS_PEOPLE_CARD_CLASS/g) || [];
  assert.ok(peopleCardUses.length >= 2, 'import + people shell');
});

test('people-card rows vertically center the pill with multi-line values', () => {
  // items-center (not items-start): wrapped Host text grows up and down
  // from the pill's middle instead of hanging below a top-stuck pill.
  assert.match(EVENT_DETAILS_PEOPLE_ROW_CLASS, /items-center/);
  assert.doesNotMatch(EVENT_DETAILS_PEOPLE_ROW_CLASS, /items-start/);
  assert.match(eventDetailsSrc, /EVENT_DETAILS_PEOPLE_ROW_CLASS/);
});

test('people values vertically center against the label badge', () => {
  assert.match(EVENT_DETAILS_PEOPLE_VALUE_CLASS, /flex/);
  assert.match(EVENT_DETAILS_PEOPLE_VALUE_CLASS, /items-center/);
  assert.match(EVENT_DETAILS_PEOPLE_VALUE_CLASS, /self-stretch/);
  assert.match(EVENT_DETAILS_PEOPLE_VALUE_CLASS, /text-\[15px\]/);
  assert.match(EVENT_DETAILS_PEOPLE_VALUE_CLASS, /font-normal/);
  assert.match(eventDetailsSrc, /EVENT_DETAILS_PEOPLE_VALUE_CLASS/);
  // Label pills stay horizontally centered; row keeps items-center.
  assert.match(EVENT_DETAILS_LABEL_PILL_CLASS, /justify-center/);
  assert.match(EVENT_DETAILS_LABEL_PILL_CLASS, /text-center/);
});

test('Artists names wrap with gap instead of overlapping flex columns', () => {
  // LAF-167: multi-name Artists must flex-wrap; Host stays single-node.
  assert.match(EVENT_DETAILS_ARTIST_NAMES_CLASS, /flex-wrap/);
  assert.match(EVENT_DETAILS_ARTIST_NAMES_CLASS, /gap-x-1\.5/);
  assert.match(EVENT_DETAILS_ARTIST_NAMES_CLASS, /gap-y-1/);
  assert.match(EVENT_DETAILS_ARTIST_NAMES_CLASS, /min-w-0/);
  assert.match(eventDetailsSrc, /EVENT_DETAILS_ARTIST_NAMES_CLASS/);
  assert.match(eventDetailsSrc, /artistDisplayParts/);
  // Each name keeps its trailing comma so wrap does not orphan ", ".
  assert.match(
    eventDetailsSrc,
    /artistDisplayParts\([\s\S]*?\.map\(\(part, idx, arr\) =>[\s\S]*?<span[\s\S]*?idx < arr\.length - 1 \? ','/
  );
  // Still people-card plain text — not genre Tag chips on this row.
  const artistsBlock = eventDetailsSrc.match(
    /artistDisplayParts\([\s\S]*?\.map\(\(part, idx, arr\) =>[\s\S]*?<\/span>\s*\)\)/
  );
  assert.ok(artistsBlock, 'expected artists map block');
  assert.doesNotMatch(artistsBlock![0], /EVENT_DETAILS_PILL_CLASS/);
});

test('EventDetails flyer has no permanent midnight card under the image', () => {
  // Loaded flyer must not sit on an absolute inset midnight mat
  // (that peeked as a gray strip under rounded flyer corners).
  assert.doesNotMatch(
    eventDetailsSrc,
    /absolute inset-0[^>]*bg-midnight/
  );
  assert.match(eventDetailsSrc, /gap-3 lg:gap-6/);
});

test('public EventDetails overlay stacks above city sticky header (LAF-179)', async () => {
  // City pages pin Search/filter/menu at z-50; public sheet must cover it.
  // Manage Events dense chrome uses the same z-[60] cover (LAF-219).
  assert.match(eventDetailsSrc, /adminEventsDenseEditOverlayClass/);
  const { adminEventsDenseEditOverlayClass } = await import(
    './adminEventsDense.ts'
  );
  const plain = adminEventsDenseEditOverlayClass(false);
  assert.match(plain, /z-\[60\]/);
  const dense = adminEventsDenseEditOverlayClass(true);
  assert.match(dense, /z-\[60\]/);
  assert.doesNotMatch(dense, /(?:^|\s)z-20(?:\s|$)/);

  // Nested / page-level dialogs must sit above the details sheet.
  const mapSrc = readFileSync(
    join(here, '../components/Dashboard/MapDialog.tsx'),
    'utf8'
  );
  const feedbackSrc = readFileSync(
    join(here, '../components/Dashboard/FeedbackDialog.tsx'),
    'utf8'
  );
  const actionSrc = readFileSync(
    join(here, '../components/overlay/ActionDialog.tsx'),
    'utf8'
  );
  const loadingSrc = readFileSync(
    join(here, '../components/overlay/LoadingDialog.tsx'),
    'utf8'
  );
  const infoSrc = readFileSync(
    join(here, '../components/Admin/InfoOverlay.tsx'),
    'utf8'
  );
  assert.match(mapSrc, /z-\[70\]/);
  assert.match(feedbackSrc, /z-\[70\]/);
  assert.match(actionSrc, /z-\[70\]/);
  assert.match(loadingSrc, /z-\[70\]/);
  assert.match(infoSrc, /z-\[80\]/);
});
