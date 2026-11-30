// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  EVENT_DETAILS_CARD_CLASS,
  EVENT_DETAILS_COPY_CTA_CLASS,
  EVENT_DETAILS_LABEL_PILL_CLASS,
  EVENT_DETAILS_LABEL_ROW_CLASS,
  EVENT_DETAILS_LABEL_VALUE_VIEW_CLASS,
  EVENT_DETAILS_OUTLINE_CTA_CLASS,
  EVENT_DETAILS_PEOPLE_STACK_CLASS,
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

test('EventDetails uses three cards, new CTAs, and hide-empty helpers', () => {
  assert.match(eventDetailsSrc, /showSpecsCard/);
  assert.match(eventDetailsSrc, /showPeopleCard/);
  assert.match(eventDetailsSrc, /showTagsCard/);
  assert.match(eventDetailsSrc, /EVENT_DETAILS_CARD_CLASS/);
  assert.match(eventDetailsSrc, /viewOriginalPostLabel/);
  assert.match(eventDetailsSrc, /postedByLabel/);
  assert.match(eventDetailsSrc, /suggestEditLabel/);
  assert.match(eventDetailsSrc, /EVENT_DETAILS_COPY_CTA_CLASS/);
  assert.match(eventDetailsSrc, /EVENT_DETAILS_OUTLINE_CTA_CLASS/);
  // Three card shells in the public tree.
  const cardUses = eventDetailsSrc.match(/EVENT_DETAILS_CARD_CLASS/g) || [];
  assert.ok(cardUses.length >= 3, 'expected at least 3 card class uses');
  // No purple AI-default classes.
  assert.doesNotMatch(eventDetailsSrc, /purple|indigo|violet/i);
});

test('layout class tokens match mock typography sizes', () => {
  assert.match(EVENT_DETAILS_CARD_CLASS, /bg-midnight/);
  assert.match(EVENT_DETAILS_COPY_CTA_CLASS, /bg-beaming-orange/);
  assert.match(EVENT_DETAILS_OUTLINE_CTA_CLASS, /border-beaming-orange/);
});

test('Copy CTA is full width; Original Post outline is narrower (w-fit)', () => {
  assert.match(EVENT_DETAILS_COPY_CTA_CLASS, /(^|\s)w-full(\s|$)/);
  assert.match(EVENT_DETAILS_OUTLINE_CTA_CLASS, /(^|\s)w-fit(\s|$)/);
  // max-w-full is fine; bare w-full would make it as wide as Copy.
  assert.doesNotMatch(EVENT_DETAILS_OUTLINE_CTA_CLASS, /(^|\s)w-full(\s|$)/);
});

test('people-card label pills center text in a shared min-width', () => {
  assert.match(EVENT_DETAILS_LABEL_PILL_CLASS, /justify-center/);
  assert.match(EVENT_DETAILS_LABEL_PILL_CLASS, /text-center/);
  assert.match(EVENT_DETAILS_LABEL_PILL_CLASS, /min-w-\[9\.5rem\]/);
});

test('people-card stack is centered; wrapped values expand from center', () => {
  assert.match(EVENT_DETAILS_PEOPLE_STACK_CLASS, /flex-col/);
  assert.match(EVENT_DETAILS_LABEL_ROW_CLASS, /flex items-start/);
  assert.match(EVENT_DETAILS_LABEL_VALUE_VIEW_CLASS, /text-center/);
  assert.match(EVENT_DETAILS_LABEL_VALUE_VIEW_CLASS, /max-w-/);
  assert.match(eventDetailsSrc, /EVENT_DETAILS_PEOPLE_STACK_CLASS/);
  assert.match(eventDetailsSrc, /EVENT_DETAILS_LABEL_ROW_CLASS/);
  assert.match(eventDetailsSrc, /EVENT_DETAILS_LABEL_VALUE_VIEW_CLASS/);
  // Card centers the stack in view mode; values no longer flex-1.
  assert.match(eventDetailsSrc, /isEdit \? '' : ' items-center'/);
  assert.doesNotMatch(
    eventDetailsSrc,
    /EVENT_DETAILS_LABEL_VALUE_CLASS \+\s*\n\s*\(isEdit \? ' text-beaming-orange flex-1' : ' flex-1'\)/
  );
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
