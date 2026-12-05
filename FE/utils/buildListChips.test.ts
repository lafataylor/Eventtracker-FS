// Run: npm test
//
// List-view chip order. Desktop stays offerings → age → Tickets.
// Mobile puts genres ahead of offerings when genres exist (LAF-84).
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildDesktopListChips,
  buildGenreOfferingChips,
  buildMobileListChips,
} from './buildListChips.ts';

test('desktop list chips are offerings then age then Tickets', () => {
  assert.deepEqual(
    buildDesktopListChips({
      offering: 'DJ Set|==|Live Band',
      genres: 'Techno, House',
      age_barrier: '18+',
      ticket_link: 'https://tickets.example',
    }),
    ['DJ Set', 'Live Band', '18+', 'Tickets']
  );
});

test('desktop ignores genres even when present', () => {
  assert.deepEqual(
    buildDesktopListChips({
      offering: 'Open Bar',
      genres: 'Disco',
    }),
    ['Open Bar']
  );
});

test('genre+offering chips omit age and Tickets (flyer / detail sparkle row)', () => {
  assert.deepEqual(
    buildGenreOfferingChips({
      offering: 'Live Music, Giveaways, Sweets, PJ Competition',
      genres: 'House, Disco',
      age_barrier: '21+',
      ticket_link: 'https://tickets.example',
    }),
    ['House', 'Disco', 'Live Music', 'Giveaways', 'Sweets', 'PJ Competition']
  );
});

test('mobile puts genres before offerings when genres exist', () => {
  assert.deepEqual(
    buildMobileListChips({
      offering: 'DJ Set, Open Bar',
      genres: 'Techno, House',
      age_barrier: '21+',
      ticket_link: 'https://tickets.example',
    }),
    ['Techno', 'House', 'DJ Set', 'Open Bar', '21+', 'Tickets']
  );
});

test('mobile without genres matches desktop offering order', () => {
  assert.deepEqual(
    buildMobileListChips({
      offering: 'DJ Set|==|Live Band',
      genres: null,
      age_barrier: '18+',
      ticket_link: 'https://tickets.example',
    }),
    ['DJ Set', 'Live Band', '18+', 'Tickets']
  );
});

test('mobile with genres and empty offerings shows genres only', () => {
  assert.deepEqual(
    buildMobileListChips({
      offering: '',
      genres: 'Techno, House',
    }),
    ['Techno', 'House']
  );
});

test('mobile skips blank genres and still appends age and Tickets', () => {
  assert.deepEqual(
    buildMobileListChips({
      offering: 'Open Bar',
      genres: '  ',
      is_age_restricted: true,
      ticket_link: 'https://tickets.example',
    }),
    ['Open Bar', '21+', 'Tickets']
  );
});

test('mobile does not repeat an offering that already appears as a genre', () => {
  assert.deepEqual(
    buildMobileListChips({
      offering: 'House, Open Bar',
      genres: 'House, Techno',
    }),
    ['House', 'Techno', 'Open Bar']
  );
});

test('age and Tickets are not duplicated when already in offerings', () => {
  // Offering "Tickets" is dropped (LAF-108); ticket_link still appends Tickets.
  assert.deepEqual(
    buildDesktopListChips({
      offering: '18+, Tickets',
      age_barrier: '18+',
      ticket_link: 'https://tickets.example',
    }),
    ['18+', 'Tickets']
  );
});

test('ticket offering tags never show as chips without a ticket_link', () => {
  assert.deepEqual(
    buildDesktopListChips({
      offering: 'DJ Set, Tickets, ticket, Open Bar',
    }),
    ['DJ Set', 'Open Bar']
  );
  assert.deepEqual(
    buildMobileListChips({
      offering: 'Tickets, Live Band',
      genres: 'Techno',
    }),
    ['Techno', 'Live Band']
  );
});

test('empty offering and genres yields only age/Tickets when present', () => {
  assert.deepEqual(
    buildMobileListChips({
      offering: '',
      genres: '',
      ticket_link: 'https://tickets.example',
    }),
    ['Tickets']
  );
});
