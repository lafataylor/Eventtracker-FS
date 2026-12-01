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
  adminSwipeActionVisible,
  adminSwipeDeleteActionClass,
  adminSwipeForegroundClass,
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
  // 2026-11-30 LAF-118: closed = no transform property (avoids ghost layer)
  assert.equal(adminSwipeForegroundStyle(0).transform, undefined);
  assert.deepEqual(adminSwipeForegroundStyle(0), {});
  assert.equal(adminSwipeActionVisible(0), false);
  assert.equal(adminSwipeActionVisible(1), true);
  assert.doesNotMatch(adminSwipeForegroundClass(0), /will-change-transform/);
  assert.match(adminSwipeForegroundClass(24), /will-change-transform/);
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

test('AdminSwipeDeleteRow resets reveal on delete, recycle, and unmount', () => {
  // 2026-11-30 LAF-118: no leftover red Delete after swipe-delete + scroll.
  assert.match(swipeRowSrc, /resetReveal/);
  assert.match(swipeRowSrc, /adminSwipeActionVisible/);
  assert.match(swipeRowSrc, /\[event\.id\]/);
  assert.match(swipeRowSrc, /return \(\) => \{\s*revealedRef\.current = 0;/);
  // Delete action only mounts while revealed (no absolute red layer when closed)
  assert.match(swipeRowSrc, /showAction \? \(/);
  // Close before awaiting delete so scroll never paints an open row
  const runDeleteIdx = swipeRowSrc.indexOf('const runDelete');
  const resetInRun = swipeRowSrc.indexOf('resetReveal()', runDeleteIdx);
  const awaitDelete = swipeRowSrc.indexOf('await deleteEvents', runDeleteIdx);
  assert.ok(runDeleteIdx >= 0 && resetInRun >= 0 && awaitDelete >= 0);
  assert.ok(resetInRun < awaitDelete);
});

test('mobile EventsSection wraps rows in AdminSwipeDeleteRow', () => {
  assert.match(eventsSectionSrc, /AdminSwipeDeleteRow/);
  assert.match(eventsSectionSrc, /md:hidden/);
  assert.match(eventsSectionSrc, /key=\{`swipe_\$\{event\.id\}`\}/);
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
