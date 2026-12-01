// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  ADMIN_SWIPE_ACTION_WIDTH,
  adminDeleteConfirmCopy,
  adminEventDetailsDeleteCtaClass,
  adminEventIdsToDelete,
  adminSwipeDeleteActionClass,
  adminSwipeForegroundStyle,
  adminSwipeMovedEnough,
  adminSwipeRevealFromDelta,
  adminSwipeRowShellClass,
  adminSwipeShouldSnapOpen,
  clampAdminSwipeOffset,
} from './adminEventSwipeDelete.ts';

const here = dirname(fileURLToPath(import.meta.url));
const eventDetailsSrc = readFileSync(
  join(here, '../components/Dashboard/EventDetails.tsx'),
  'utf8'
);
const eventsSectionSrc = readFileSync(
  join(here, '../components/Admin/EventsSection.tsx'),
  'utf8'
);
const swipeRowSrc = readFileSync(
  join(here, '../components/Admin/AdminSwipeDeleteRow.tsx'),
  'utf8'
);

test('adminEventIdsToDelete expands series_ids and dedupes', () => {
  assert.deepEqual(adminEventIdsToDelete({ id: 10, series_ids: null }), [
    '10',
  ]);
  assert.deepEqual(adminEventIdsToDelete({ id: 10, series_ids: [] }), ['10']);
  assert.deepEqual(
    adminEventIdsToDelete({ id: 10, series_ids: [10, 11, 12, 11] }),
    ['10', '11', '12']
  );
});

test('adminDeleteConfirmCopy warns when a series has many dates', () => {
  const one = adminDeleteConfirmCopy({ seriesCount: 1 });
  assert.equal(one.title, 'Confirm Delete');
  assert.match(one.body, /permanently delete this event/i);
  assert.doesNotMatch(one.body, /dates/i);

  const many = adminDeleteConfirmCopy({ seriesCount: 4 });
  assert.equal(many.title, 'Confirm Delete');
  assert.match(many.body, /4 dates/);
});

test('swipe reveal clamps and snaps past 40%', () => {
  assert.equal(clampAdminSwipeOffset(-5), 0);
  assert.equal(clampAdminSwipeOffset(40), 40);
  assert.equal(clampAdminSwipeOffset(999), ADMIN_SWIPE_ACTION_WIDTH);

  assert.equal(adminSwipeRevealFromDelta(100, 60, 0), 40);
  assert.equal(adminSwipeRevealFromDelta(100, 120, 0), 0); // right swipe closes
  assert.equal(
    adminSwipeRevealFromDelta(100, 0, 0),
    ADMIN_SWIPE_ACTION_WIDTH
  );

  assert.equal(adminSwipeShouldSnapOpen(ADMIN_SWIPE_ACTION_WIDTH * 0.39), false);
  assert.equal(adminSwipeShouldSnapOpen(ADMIN_SWIPE_ACTION_WIDTH * 0.4), true);
});

test('foreground style translates left by revealed px', () => {
  assert.equal(
    adminSwipeForegroundStyle(24).transform,
    'translateX(-24px)'
  );
});

test('tap vs swipe: horizontal motion past threshold counts', () => {
  assert.equal(adminSwipeMovedEnough(0, 0, 3, 1), false);
  assert.equal(adminSwipeMovedEnough(0, 0, 12, 2), true);
  // Mostly vertical scroll should not count as swipe
  assert.equal(adminSwipeMovedEnough(0, 0, 10, 40), false);
});

test('action and shell classes use solid-red Delete reveal', () => {
  assert.match(adminSwipeRowShellClass(), /overflow-hidden/);
  assert.match(adminSwipeDeleteActionClass(), /bg-solid-red/);
  assert.match(adminEventDetailsDeleteCtaClass(), /bg-solid-red/);
  assert.match(adminEventDetailsDeleteCtaClass(), /(^|\s)w-full(\s|$)/);
});

test('AdminSwipeDeleteRow deletes on red Delete with no ActionDialog', () => {
  // 2026-11-30 LAF-117: swipe + Delete is enough; no second confirm.
  assert.doesNotMatch(swipeRowSrc, /showActionDialog/);
  assert.doesNotMatch(swipeRowSrc, /adminDeleteConfirmCopy/);
  assert.match(swipeRowSrc, /deleteEvents/);
  assert.match(swipeRowSrc, /adminEventIdsToDelete/);
  assert.match(swipeRowSrc, /requestMiddleware/);
  assert.match(swipeRowSrc, /runDelete/);
});

test('mobile EventsSection wraps rows in AdminSwipeDeleteRow', () => {
  assert.match(eventsSectionSrc, /AdminSwipeDeleteRow/);
  assert.match(eventsSectionSrc, /md:hidden/);
});

test('admin EventDetails wires Delete CTA with confirm', () => {
  assert.match(eventDetailsSrc, /adminEventDetailsDeleteCtaClass/);
  assert.match(eventDetailsSrc, /onDeleteEventHandler|Delete Event/);
  assert.match(eventDetailsSrc, /showActionDialog/);
  assert.match(eventDetailsSrc, /deleteEvents/);
  // Delete lives in the isEdit footer next to Save
  assert.match(
    eventDetailsSrc,
    /isEdit\s*&&\s*\([\s\S]*?Delete Event[\s\S]*?Save Event|isEdit\s*&&\s*\([\s\S]*?Save Event[\s\S]*?Delete Event/
  );
});
