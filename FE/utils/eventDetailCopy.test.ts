// Run: npm test
//
// Event detail polish + redesign (LAF-92): quiet disclaimer, no RSVP CTA,
// no bio line, Instagram handle is a compact profile link, Copy Event Link
// is the filled orange CTA, View Original Post is outlined.
// LAF-181: Tickets returns when ticket_link is a real sales URL.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  EVENT_DETAIL_DISCLAIMER_EN,
  copyEventLinkLabel,
  eventDetailDisclaimer,
  instagramProfileUrl,
  resolveTicketSalesUrl,
  shouldShowTicketDetailsButton,
  ticketDetailsLabel,
} from './eventDetailCopy.ts';

const here = dirname(fileURLToPath(import.meta.url));
const eventDetailsSrc = readFileSync(
  join(here, '../components/Dashboard/EventDetails.tsx'),
  'utf8'
);

test('disclaimer uses a comma, not an em dash', () => {
  assert.equal(
    EVENT_DETAIL_DISCLAIMER_EN,
    'Some details may be incorrect, always confirm before you pull up.'
  );
  assert.doesNotMatch(EVENT_DETAIL_DISCLAIMER_EN, /—/);
  assert.equal(
    eventDetailDisclaimer('en'),
    EVENT_DETAIL_DISCLAIMER_EN
  );
  assert.match(eventDetailDisclaimer('es'), /incorrectos/);
});

test('instagramProfileUrl strips leading @ and builds a profile URL', () => {
  assert.equal(
    instagramProfileUrl('@lafaslist'),
    'https://instagram.com/lafaslist'
  );
  assert.equal(
    instagramProfileUrl('lafaslist'),
    'https://instagram.com/lafaslist'
  );
  assert.equal(instagramProfileUrl(null), null);
  assert.equal(instagramProfileUrl(''), null);
  assert.equal(instagramProfileUrl('@'), null);
});

test('resolveTicketSalesUrl keeps real sales URLs', () => {
  assert.equal(
    resolveTicketSalesUrl('https://linktr.ee/rlounge_tokyo'),
    'https://linktr.ee/rlounge_tokyo'
  );
  assert.equal(
    resolveTicketSalesUrl('  https://dice.fm/event/abc  '),
    'https://dice.fm/event/abc'
  );
  assert.equal(
    resolveTicketSalesUrl('ra.co/events/123'),
    'https://ra.co/events/123'
  );
});

test('resolveTicketSalesUrl rejects missing, junk, and Instagram URLs', () => {
  assert.equal(resolveTicketSalesUrl(null), null);
  assert.equal(resolveTicketSalesUrl(''), null);
  assert.equal(resolveTicketSalesUrl('   '), null);
  assert.equal(resolveTicketSalesUrl('not a url'), null);
  assert.equal(resolveTicketSalesUrl('ftp://files.example/tix'), null);
  // Legacy extractor wrote the Instagram post into ticket_link.
  assert.equal(
    resolveTicketSalesUrl('https://www.instagram.com/p/Dgkrzd4yRir/'),
    null
  );
  assert.equal(
    resolveTicketSalesUrl('https://instagram.com/rlounge_tokyo'),
    null
  );
  // Do not invent a profile URL from link_in_bio alone.
  assert.equal(resolveTicketSalesUrl(undefined), null);
});

test('Tickets shows only when ticket_link resolves to a sales URL', () => {
  assert.equal(shouldShowTicketDetailsButton('https://tickets.example'), true);
  assert.equal(
    shouldShowTicketDetailsButton('https://instagram.com/p/abc'),
    false
  );
  assert.equal(shouldShowTicketDetailsButton(null), false);
  assert.equal(shouldShowTicketDetailsButton(''), false);
});

test('ticketDetailsLabel is short and bilingual', () => {
  assert.equal(ticketDetailsLabel('en'), 'Tickets');
  assert.equal(ticketDetailsLabel('es'), 'Boletos');
  assert.equal(ticketDetailsLabel(null), 'Tickets');
});

test('copyEventLinkLabel is bilingual', () => {
  assert.equal(copyEventLinkLabel('en'), 'Copy Event Link');
  assert.equal(copyEventLinkLabel('es'), 'Copiar Link del Evento');
  assert.equal(copyEventLinkLabel(null), 'Copy Event Link');
});

test('EventDetails wires Tickets outline CTA from resolveTicketSalesUrl', () => {
  assert.match(eventDetailsSrc, /eventDetailDisclaimer/);
  assert.match(eventDetailsSrc, /instagramProfileUrl/);
  assert.match(eventDetailsSrc, /copyEventLinkLabel/);
  assert.match(eventDetailsSrc, /resolveTicketSalesUrl/);
  assert.match(eventDetailsSrc, /ticketDetailsLabel/);
  assert.doesNotMatch(
    eventDetailsSrc,
    /Link was found in user|Link encontrado en la bio/
  );
  // RSVP CTA stays gone.
  assert.doesNotMatch(
    eventDetailsSrc,
    /['"`](RSVP Details|Detalles de RSVP)['"`]/
  );
  // Tickets uses the same outline class as View Original Post, below Copy.
  assert.match(
    eventDetailsSrc,
    /ticketHref[\s\S]*?EVENT_DETAILS_OUTLINE_CTA_CLASS[\s\S]*?ticketDetailsLabel/
  );
  assert.match(
    eventDetailsSrc,
    /copyEventLinkLabel[\s\S]*?ticketHref[\s\S]*?viewOriginalPostLabel|ticketDetailsLabel[\s\S]*?viewOriginalPostLabel/
  );
  // Footer source block left-aligned.
  assert.match(eventDetailsSrc, /self-start[\s\S]*?text-left/);
});

// 2026-11-16: owner — "Instagram text should not be full width button."
test('IG handle is a compact inline link, not a full-width button', () => {
  const handleAnchor = eventDetailsSrc.match(
    /href=\{posterProfileUrl\}[\s\S]*?className="([^"]*)"[\s\S]*?\{posterHandle\}/
  );
  assert.ok(handleAnchor, 'expected poster handle <a href={posterProfileUrl}>');
  const className = handleAnchor[1];
  assert.match(className, /\binline\b/);
  assert.match(className, /text-beaming-orange/);
  assert.match(className, /\bunderline\b/);
  assert.doesNotMatch(className, /\bflex-1\b/);
  assert.doesNotMatch(className, /\bw-full\b/);
  assert.doesNotMatch(className, /\bw-\[90%\]\b/);
  assert.doesNotMatch(className, /\bbg-beaming-orange\b/);
  assert.doesNotMatch(className, /\bp-3\b/);
  assert.match(eventDetailsSrc, /postedByLabel/);
});

test('Copy Event Link is a centered filled orange CTA, not a midnight underline bar', () => {
  assert.match(eventDetailsSrc, /copyEventLinkLabel/);
  assert.match(eventDetailsSrc, /EVENT_DETAILS_COPY_CTA_CLASS/);
  assert.match(eventDetailsSrc, /handleCopyLink/);
  const layoutSrc = readFileSync(
    join(here, './eventDetailsLayout.ts'),
    'utf8'
  );
  assert.match(layoutSrc, /EVENT_DETAILS_COPY_CTA_CLASS[\s\S]*?self-center/);
  assert.doesNotMatch(
    eventDetailsSrc,
    /rounded-lg bg-midnight[\s\S]{0,400}?Copy Event Link|text-xs underline px-2 text-right text-beaming-orange flex-1/
  );
});
