// Event details swipe navigation (owner request, 2026-12-13).
// Once the details sheet is open, a left swipe opens the next event and a
// right swipe opens the previous event in the list the user was browsing.
// Sections register the order they actually paint (sort + in-region first);
// concatenated in page order, first copy of a spanning event wins.

export const EVENT_DETAILS_SWIPE_MIN_PX = 56;

/** Short slide so the sheet keeps up with a swipe without a long wait. */
export const EVENT_DETAILS_SWIPE_SLIDE_MS = 180;

/** Start following only after a small horizontal move, so taps stay taps. */
export const EVENT_DETAILS_SWIPE_FOLLOW_PX = 8;

/** First/last cards nudge, then snap back. They do not leave the screen. */
export const EVENT_DETAILS_SWIPE_RESIST_RATIO = 0.28;

export type EventDetailsSwipeDirection = 'next' | 'prev';

export type BrowseEvent = {
  id: number;
};

export type BrowseSection = {
  order: number;
  events: BrowseEvent[];
};

const browseSections = new Map<string, BrowseSection>();
let nextBrowseSectionOrder = 0;

export function nextBrowseOrder(): number {
  nextBrowseSectionOrder += 1;
  return nextBrowseSectionOrder;
}

export function registerBrowseSection(
  id: string,
  order: number,
  events: BrowseEvent[]
): void {
  browseSections.set(id, { order, events: events.slice() });
}

export function unregisterBrowseSection(id: string): void {
  browseSections.delete(id);
}

export function resetBrowseSectionsForTests(): void {
  browseSections.clear();
  nextBrowseSectionOrder = 0;
}

export function concatBrowseSections(
  sections: BrowseSection[]
): BrowseEvent[] {
  const ordered = sections.slice().sort((a, b) => a.order - b.order);
  const seen = new Set<number>();
  const list: BrowseEvent[] = [];
  for (const section of ordered) {
    for (const event of section.events) {
      if (event == null || seen.has(event.id)) continue;
      seen.add(event.id);
      list.push(event);
    }
  }
  return list;
}

export function currentBrowseList(): BrowseEvent[] {
  return concatBrowseSections(Array.from(browseSections.values()));
}

export function browseListForOpenedEvent<T extends BrowseEvent>(
  openedId: number,
  openedEvent?: T
): Array<BrowseEvent | T> {
  const list = currentBrowseList();
  if (list.some((event) => event.id === openedId)) {
    return list;
  }
  if (openedEvent) {
    return [openedEvent];
  }
  return list;
}

export function neighborBrowseEvent<T extends BrowseEvent>(
  list: T[],
  currentId: number,
  direction: EventDetailsSwipeDirection
): T | null {
  const index = list.findIndex((event) => event.id === currentId);
  if (index < 0) return null;
  const nextIndex = direction === 'next' ? index + 1 : index - 1;
  if (nextIndex < 0 || nextIndex >= list.length) return null;
  return list[nextIndex];
}

export function eventDetailsSwipeDirection(
  startX: number,
  startY: number,
  endX: number,
  endY: number,
  minPx: number = EVENT_DETAILS_SWIPE_MIN_PX
): EventDetailsSwipeDirection | null {
  const dx = endX - startX;
  const dy = endY - startY;
  if (Math.abs(dx) < minPx) return null;
  // Vertical scroll of the sheet must keep working.
  if (Math.abs(dx) <= Math.abs(dy)) return null;
  return dx < 0 ? 'next' : 'prev';
}

export function shouldHandleEventDetailsSwipe(opts: {
  isEdit: boolean;
  imageDialogOpen: boolean;
  mapDialogOpen: boolean;
  feedbackDialogOpen: boolean;
}): boolean {
  if (opts.isEdit) return false;
  if (opts.imageDialogOpen || opts.mapDialogOpen || opts.feedbackDialogOpen) {
    return false;
  }
  return true;
}

type MatchMediaFn = (query: string) => { matches: boolean };

export function eventDetailsPrefersReducedMotion(
  matchMedia?: MatchMediaFn
): boolean {
  const query =
    matchMedia ||
    (typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? window.matchMedia.bind(window)
      : null);
  if (!query) return false;
  try {
    return Boolean(query('(prefers-reduced-motion: reduce)').matches);
  } catch {
    return false;
  }
}

export function eventDetailsSwipeShouldFollowPointer(
  startX: number,
  startY: number,
  currentX: number,
  currentY: number,
  minPx: number = EVENT_DETAILS_SWIPE_FOLLOW_PX
): boolean {
  const dx = currentX - startX;
  const dy = currentY - startY;
  if (Math.abs(dx) < minPx) return false;
  // Vertical sheet scroll keeps the card still.
  if (Math.abs(dx) <= Math.abs(dy)) return false;
  return true;
}

export function eventDetailsSwipeDragX(
  dx: number,
  hasNeighbor: boolean
): number {
  if (!Number.isFinite(dx) || dx === 0) return 0;
  if (hasNeighbor) return dx;
  return dx * EVENT_DETAILS_SWIPE_RESIST_RATIO;
}

function swipeSlideDistance(sheetWidth: number): number {
  const width = Number.isFinite(sheetWidth) ? sheetWidth : 0;
  return Math.max(width, 240) + 24;
}

export function eventDetailsSwipeExitX(
  direction: EventDetailsSwipeDirection,
  sheetWidth: number
): number {
  const dist = swipeSlideDistance(sheetWidth);
  return direction === 'next' ? -dist : dist;
}

export function eventDetailsSwipeEnterFromX(
  direction: EventDetailsSwipeDirection,
  sheetWidth: number
): number {
  const dist = swipeSlideDistance(sheetWidth);
  return direction === 'next' ? dist : -dist;
}

export function eventDetailsSwipeSheetStyle(opts: {
  offsetX: number;
  animating: boolean;
  reducedMotion: boolean;
}): { transform?: string; transition?: string; willChange?: string } {
  // Idle and reduced-motion sheets stay untransformed. A leftover
  // translateX(0) keeps a compositor layer (same lesson as admin swipe).
  if (opts.reducedMotion) return {};
  if (!opts.animating && opts.offsetX === 0) return {};
  return {
    transform: `translateX(${opts.offsetX}px)`,
    transition: opts.animating
      ? `transform ${EVENT_DETAILS_SWIPE_SLIDE_MS}ms ease-out`
      : 'none',
    willChange: 'transform',
  };
}
