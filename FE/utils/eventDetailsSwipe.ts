// Event details swipe navigation (owner request, 2026-12-13).
// Once the details sheet is open, a left swipe opens the next event and a
// right swipe opens the previous event in the list the user was browsing.
// Sections register the order they actually paint (sort + in-region first);
// concatenated in page order, first copy of a spanning event wins.

export const EVENT_DETAILS_SWIPE_MIN_PX = 56;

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
