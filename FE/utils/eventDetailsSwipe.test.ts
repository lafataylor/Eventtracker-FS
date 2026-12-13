// Run: npm test
// Event details: swipe left/right to the next/previous event in the
// list the user was browsing (owner request, 2026-12-13).
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  EVENT_DETAILS_SWIPE_MIN_PX,
  EVENT_DETAILS_SWIPE_SLIDE_MS,
  browseListForOpenedEvent,
  concatBrowseSections,
  eventDetailsPrefersReducedMotion,
  eventDetailsSwipeDirection,
  eventDetailsSwipeDragX,
  eventDetailsSwipeEnterFromX,
  eventDetailsSwipeExitX,
  eventDetailsSwipeSheetStyle,
  eventDetailsSwipeShouldFollowPointer,
  neighborBrowseEvent,
  registerBrowseSection,
  resetBrowseSectionsForTests,
  shouldHandleEventDetailsSwipe,
  unregisterBrowseSection,
} from './eventDetailsSwipe.ts';

const here = dirname(fileURLToPath(import.meta.url));
const eventDetailsSrc = readFileSync(
  join(here, '../components/Dashboard/EventDetails.tsx'),
  'utf8'
);
const swipeHelperSrc = readFileSync(
  join(here, './eventDetailsSwipe.ts'),
  'utf8'
);
const eventsSectionSrc = readFileSync(
  join(here, '../components/Dashboard/EventsSection.tsx'),
  'utf8'
);
const adminSwipeSrc = readFileSync(
  join(here, '../components/Admin/AdminSwipeDeleteRow.tsx'),
  'utf8'
);

type MiniEvent = { id: number; name?: string };

function events(...ids: number[]): MiniEvent[] {
  return ids.map((id) => ({ id, name: `Event ${id}` }));
}

test('swipe left goes to the next event; swipe right goes to the previous', () => {
  assert.equal(
    eventDetailsSwipeDirection(200, 80, 200 - EVENT_DETAILS_SWIPE_MIN_PX - 4, 84),
    'next'
  );
  assert.equal(
    eventDetailsSwipeDirection(80, 80, 80 + EVENT_DETAILS_SWIPE_MIN_PX + 4, 76),
    'prev'
  );
});

test('short or mostly-vertical motion is not a details swipe', () => {
  assert.equal(eventDetailsSwipeDirection(100, 100, 130, 104), null);
  assert.equal(eventDetailsSwipeDirection(100, 40, 160, 180), null);
  assert.equal(
    eventDetailsSwipeDirection(100, 40, 100 - EVENT_DETAILS_SWIPE_MIN_PX, 40),
    'next'
  );
});

test('neighbor keeps the browsing list order and does not wrap', () => {
  const list = events(10, 20, 30);
  assert.equal(neighborBrowseEvent(list, 20, 'next')?.id, 30);
  assert.equal(neighborBrowseEvent(list, 20, 'prev')?.id, 10);
  assert.equal(neighborBrowseEvent(list, 10, 'prev'), null);
  assert.equal(neighborBrowseEvent(list, 30, 'next'), null);
});

test('concatenated sections keep page order and the first copy of a spanning event', () => {
  const concatenated = concatBrowseSections([
    { order: 2, events: events(5, 6) },
    { order: 0, events: events(1, 2) },
    { order: 1, events: events(2, 3, 4) },
  ]);
  assert.deepEqual(
    concatenated.map((event) => event.id),
    [1, 2, 3, 4, 5, 6]
  );
});

test('registered expanded sections form the current browsing list', () => {
  resetBrowseSectionsForTests();
  registerBrowseSection('tomorrow', 2, events(7, 8));
  registerBrowseSection('today', 1, events(3, 4));
  registerBrowseSection('search', 0, events(9));
  assert.deepEqual(
    browseListForOpenedEvent(4).map((event) => event.id),
    [9, 3, 4, 7, 8]
  );
  unregisterBrowseSection('search');
  assert.deepEqual(
    browseListForOpenedEvent(4).map((event) => event.id),
    [3, 4, 7, 8]
  );
  resetBrowseSectionsForTests();
});

test('if the opened event is missing from the live list, keep the opened event as a one-item list', () => {
  resetBrowseSectionsForTests();
  registerBrowseSection('today', 1, events(1, 2));
  const list = browseListForOpenedEvent(99, { id: 99, name: 'Deep link' });
  assert.deepEqual(
    list.map((event) => event.id),
    [99]
  );
  resetBrowseSectionsForTests();
});

test('swipe is ignored in edit mode and while a nested dialog is open', () => {
  assert.equal(
    shouldHandleEventDetailsSwipe({
      isEdit: true,
      imageDialogOpen: false,
      mapDialogOpen: false,
      feedbackDialogOpen: false,
    }),
    false
  );
  assert.equal(
    shouldHandleEventDetailsSwipe({
      isEdit: false,
      imageDialogOpen: true,
      mapDialogOpen: false,
      feedbackDialogOpen: false,
    }),
    false
  );
  assert.equal(
    shouldHandleEventDetailsSwipe({
      isEdit: false,
      imageDialogOpen: false,
      mapDialogOpen: true,
      feedbackDialogOpen: false,
    }),
    false
  );
  assert.equal(
    shouldHandleEventDetailsSwipe({
      isEdit: false,
      imageDialogOpen: false,
      mapDialogOpen: false,
      feedbackDialogOpen: true,
    }),
    false
  );
  assert.equal(
    shouldHandleEventDetailsSwipe({
      isEdit: false,
      imageDialogOpen: false,
      mapDialogOpen: false,
      feedbackDialogOpen: false,
    }),
    true
  );
});

test('horizontal drag follows the finger; vertical scroll does not', () => {
  assert.equal(
    eventDetailsSwipeShouldFollowPointer(100, 80, 112, 82),
    true
  );
  assert.equal(
    eventDetailsSwipeShouldFollowPointer(100, 80, 104, 82),
    false
  );
  assert.equal(
    eventDetailsSwipeShouldFollowPointer(100, 40, 130, 90),
    false
  );
});

test('drag offset follows the pointer when a neighbor exists', () => {
  assert.equal(eventDetailsSwipeDragX(-72, true), -72);
  assert.equal(eventDetailsSwipeDragX(64, true), 64);
});

test('first and last events resist the drag instead of sliding away', () => {
  const resisted = eventDetailsSwipeDragX(-80, false);
  assert.ok(resisted < 0);
  assert.ok(Math.abs(resisted) < 80);
  assert.equal(eventDetailsSwipeDragX(0, false), 0);
});

test('exit and enter slides follow left-next / right-previous', () => {
  assert.ok(eventDetailsSwipeExitX('next', 360) < 0);
  assert.ok(eventDetailsSwipeExitX('prev', 360) > 0);
  assert.ok(eventDetailsSwipeEnterFromX('next', 360) > 0);
  assert.ok(eventDetailsSwipeEnterFromX('prev', 360) < 0);
});

test('idle sheet has no leftover transform; reduced motion skips the slide', () => {
  assert.deepEqual(
    eventDetailsSwipeSheetStyle({
      offsetX: 0,
      animating: false,
      reducedMotion: false,
    }),
    {}
  );
  assert.deepEqual(
    eventDetailsSwipeSheetStyle({
      offsetX: -40,
      animating: false,
      reducedMotion: true,
    }),
    {}
  );
  const dragging = eventDetailsSwipeSheetStyle({
    offsetX: -40,
    animating: false,
    reducedMotion: false,
  });
  assert.equal(dragging.transform, 'translateX(-40px)');
  assert.equal(dragging.transition, 'none');
  const sliding = eventDetailsSwipeSheetStyle({
    offsetX: -400,
    animating: true,
    reducedMotion: false,
  });
  assert.equal(sliding.transform, 'translateX(-400px)');
  assert.match(sliding.transition || '', new RegExp(`${EVENT_DETAILS_SWIPE_SLIDE_MS}ms`));
});

test('reduced-motion helper reads prefers-reduced-motion', () => {
  assert.equal(
    eventDetailsPrefersReducedMotion(() => ({ matches: true }) as MediaQueryList),
    true
  );
  assert.equal(
    eventDetailsPrefersReducedMotion(() => ({ matches: false }) as MediaQueryList),
    false
  );
  assert.equal(eventDetailsPrefersReducedMotion(), false);
});

test('EventDetails wires swipe navigation without dropping close or flyer tap', () => {
  assert.match(eventDetailsSrc, /eventDetailsSwipeDirection/);
  assert.match(eventDetailsSrc, /neighborBrowseEvent/);
  assert.match(eventDetailsSrc, /browseListForOpenedEvent/);
  assert.match(eventDetailsSrc, /shouldHandleEventDetailsSwipe/);
  assert.match(eventDetailsSrc, /showEvent\(/);
  assert.match(eventDetailsSrc, /closeDetails/);
  assert.match(eventDetailsSrc, /showImage/);
  // Nested flyer / map / feedback still own the gesture while they are open.
  assert.match(eventDetailsSrc, /imageDialog/);
  // Mouse drags must not start a text selection; that cancelled the next swipe.
  assert.match(eventDetailsSrc, /select-none/);
  assert.match(eventDetailsSrc, /onDragStart/);
  // Capturing the pointer on the sheet retargets mouse clicks away from
  // the flyer, close X, heart, and copy button.
  assert.doesNotMatch(eventDetailsSrc, /setPointerCapture/);
});

test('EventDetails slides the open card and does not preload a stack', () => {
  assert.match(eventDetailsSrc, /eventDetailsSwipeShouldFollowPointer/);
  assert.match(eventDetailsSrc, /eventDetailsSwipeDragX/);
  assert.match(eventDetailsSrc, /eventDetailsSwipeSheetStyle/);
  assert.match(eventDetailsSrc, /eventDetailsPrefersReducedMotion/);
  assert.match(eventDetailsSrc, /eventDetailsSwipeExitX/);
  assert.match(eventDetailsSrc, /eventDetailsSwipeEnterFromX/);
  assert.match(eventDetailsSrc, /pointermove/);
  // One sheet only. A Tinder stack of neighbor cards would bog the page down.
  assert.equal((eventDetailsSrc.match(/<EventDetails/g) || []).length, 0);
  assert.doesNotMatch(eventDetailsSrc, /preload/i);
  assert.doesNotMatch(
    eventDetailsSrc,
    /browseListForOpenedEvent\([\s\S]{0,240}\.map\(/
  );
  assert.match(swipeHelperSrc, /willChange/);
  // Edit mode still cannot swipe, so the slide helpers stay behind the same gate.
  assert.match(eventDetailsSrc, /shouldHandleEventDetailsSwipe/);
});

test('EventsSection publishes the rendered list order for details swipe', () => {
  assert.match(eventsSectionSrc, /registerBrowseSection/);
  assert.match(eventsSectionSrc, /unregisterBrowseSection/);
  assert.match(eventsSectionSrc, /orderedEvents/);
});

test('admin list swipe-to-delete is unchanged', () => {
  assert.match(adminSwipeSrc, /Gmail-style swipe-left/);
  assert.match(adminSwipeSrc, /onTouchStart/);
  assert.doesNotMatch(adminSwipeSrc, /eventDetailsSwipeDirection/);
});
