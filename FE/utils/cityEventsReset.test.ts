// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  emptyCityEventsState,
  shouldApplyCityFetch,
  shouldResetCityEvents,
} from './cityEventsReset.ts';

test('shouldResetCityEvents is true when the slug changes', () => {
  assert.equal(shouldResetCityEvents('losangeles', 'mexicocity'), true);
  assert.equal(shouldResetCityEvents('tokyo', 'tokyo'), false);
});

test('shouldResetCityEvents stays false when either side is empty', () => {
  assert.equal(shouldResetCityEvents('', 'tokyo'), false);
  assert.equal(shouldResetCityEvents('tokyo', ''), false);
  assert.equal(shouldResetCityEvents(null, 'tokyo'), false);
});

test('emptyCityEventsState clears every bucket and marks all loading', () => {
  const s = emptyCityEventsState();
  assert.equal(s.todayEvents, null);
  assert.equal(s.tomorrowEvents, null);
  assert.equal(s.weekendEvents, null);
  assert.equal(s.weekEvents, null);
  assert.equal(s.yearEvents, null);
  assert.equal(s.lastYearEvents, null);
  assert.equal(s.filteredEvents, null);
  assert.equal(s.isFetchingEvents, true);
  assert.equal(s.isTodayLoading, true);
  assert.equal(s.isTomorrowLoading, true);
  assert.equal(s.isWeekendLoading, true);
  assert.equal(s.isWeekLoading, true);
  assert.equal(s.isYearLoading, true);
  assert.equal(s.isLastYearLoading, true);
});

test('shouldApplyCityFetch drops cancelled or cross-city responses', () => {
  assert.equal(shouldApplyCityFetch(true, 'la', 'la'), false);
  assert.equal(shouldApplyCityFetch(false, 'la', 'tokyo'), false);
  assert.equal(shouldApplyCityFetch(false, 'tokyo', 'tokyo'), true);
});
