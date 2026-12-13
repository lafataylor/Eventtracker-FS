// Admin Manage Events: Gmail-style swipe-left-to-delete on mobile list
// rows, plus shared confirm copy / id expansion for details Delete.
// 2026-11-30 LAF-114. Series rows expand to every occurrence (same rule as
// the selection delete bar on /admin/events).

/** Width of the red Delete reveal behind a list row (px). */
export const ADMIN_SWIPE_ACTION_WIDTH = 80;

/** Fraction of action width that snaps the row open on release. */
export const ADMIN_SWIPE_OPEN_RATIO = 0.4;

/**
 * Ids to send to admin/event/ DELETE for one list/details card.
 * A recurring series stands for every future date in series_ids.
 */
export function adminEventIdsToDelete(event: {
  id: number | string;
  series_ids?: number[] | null;
}): string[] {
  const series =
    event.series_ids && event.series_ids.length > 0
      ? event.series_ids
      : [Number(event.id)];
  return Array.from(new Set(series.map(String)));
}

/**
 * After a phone swipe delete, drop that card from the already-loaded
 * Events window. 2026-12-12 LAF-251: refetching the first 25 replaced a
 * scrolled list and covered it with Please Wait.
 * removedCount matches bulk Delete: series_ids length, not one card.
 */
export function adminInboxAfterSwipeDelete<
  T extends { id: number | string; series_ids?: number[] | null },
>(
  events: T[],
  deleted: { id: number | string; series_ids?: number[] | null }
): { events: T[]; removedCount: number } {
  const ids = new Set(adminEventIdsToDelete(deleted));
  ids.add(String(deleted.id));
  return {
    events: events.filter((row) => !ids.has(String(row.id))),
    removedCount: adminEventIdsToDelete(deleted).length,
  };
}

export function adminDeleteConfirmCopy(opts: {
  seriesCount: number;
}): { title: string; body: string } {
  const title = 'Confirm Delete';
  if (opts.seriesCount > 1) {
    return {
      title,
      body:
        `Are you sure you want to permanently delete this event and all ` +
        `${opts.seriesCount} dates? This cannot be undone.`,
    };
  }
  return {
    title,
    body: 'Are you sure you want to permanently delete this event? This cannot be undone.',
  };
}

/** Clamp revealed swipe distance to [0, max]. */
export function clampAdminSwipeOffset(
  revealed: number,
  max: number = ADMIN_SWIPE_ACTION_WIDTH
): number {
  if (!Number.isFinite(revealed) || revealed <= 0) return 0;
  if (revealed >= max) return max;
  return revealed;
}

/**
 * How far the Delete action is revealed after a leftward drag.
 * `openOffset` is the snap position at touch start (0 or fully open).
 */
export function adminSwipeRevealFromDelta(
  startX: number,
  currentX: number,
  openOffset: number,
  max: number = ADMIN_SWIPE_ACTION_WIDTH
): number {
  const delta = startX - currentX; // positive = finger moved left
  return clampAdminSwipeOffset(openOffset + delta, max);
}

/** Snap open when the finger released past OPEN_RATIO of the action width. */
export function adminSwipeShouldSnapOpen(
  revealed: number,
  max: number = ADMIN_SWIPE_ACTION_WIDTH,
  ratio: number = ADMIN_SWIPE_OPEN_RATIO
): boolean {
  return revealed >= max * ratio;
}

/**
 * Foreground transform for the swipe row.
 * 2026-11-30 LAF-118: when closed, return no transform (not translateX(0)).
 * A lingering translateX(0) + will-change keeps a compositor layer that can
 * ghost the red Delete at the viewport bottom-right while scrolling.
 */
export function adminSwipeForegroundStyle(revealed: number): {
  transform?: string;
} {
  const x = clampAdminSwipeOffset(revealed);
  if (x <= 0) return {};
  return { transform: `translateX(${-x}px)` };
}

/** Red Delete stays out of the DOM when closed — avoids leftover paint. */
export function adminSwipeActionVisible(revealed: number): boolean {
  return clampAdminSwipeOffset(revealed) > 0;
}

/** Track horizontal movement enough to treat the gesture as a swipe, not a tap. */
export function adminSwipeMovedEnough(
  startX: number,
  startY: number,
  currentX: number,
  currentY: number,
  thresholdPx: number = 8
): boolean {
  const dx = Math.abs(currentX - startX);
  const dy = Math.abs(currentY - startY);
  return dx > thresholdPx && dx > dy;
}

export function adminSwipeRowShellClass(): string {
  return 'relative w-full overflow-hidden rounded-xl';
}

export function adminSwipeDeleteActionClass(): string {
  return (
    'absolute inset-y-0 right-0 flex items-center justify-center ' +
    'bg-solid-red text-white font-semibold text-sm select-none'
  );
}

export function adminSwipeForegroundClass(revealed: number = 0): string {
  // 2026-11-30 LAF-118: only promote a transform layer while open/swiping.
  const base = 'relative z-[1] bg-transparent touch-pan-y';
  return adminSwipeActionVisible(revealed)
    ? `${base} will-change-transform`
    : base;
}

/** Details-page Delete CTA: solid red, full width, matches Save shape. */
export function adminEventDetailsDeleteCtaClass(): string {
  return (
    'w-full flex justify-center items-center gap-3 rounded-xl ' +
    'bg-solid-red text-white border-0 ' +
    'px-4 py-3.5 font-semibold hover:cursor-pointer ' +
    'hover:brightness-110 self-center'
  );
}
