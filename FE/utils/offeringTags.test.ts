// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { filterOfferingTags, isTicketOfferingTag } from './offeringTags.ts';

test('isTicketOfferingTag matches ticket/tickets case-insensitively', () => {
  assert.equal(isTicketOfferingTag('Tickets'), true);
  assert.equal(isTicketOfferingTag('ticket'), true);
  assert.equal(isTicketOfferingTag(' TICKETS '), true);
  assert.equal(isTicketOfferingTag('DJ Set'), false);
  assert.equal(isTicketOfferingTag('tix'), false);
  assert.equal(isTicketOfferingTag('Buy Tickets'), false);
  assert.equal(isTicketOfferingTag(null), false);
  assert.equal(isTicketOfferingTag(''), false);
});

test('filterOfferingTags drops ticket labels and keeps the rest', () => {
  assert.deepEqual(filterOfferingTags(['DJ Set', 'Tickets', 'Open Bar', 'ticket']), [
    'DJ Set',
    'Open Bar',
  ]);
  assert.deepEqual(filterOfferingTags([]), []);
});
