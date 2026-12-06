// Flyer list/grid loading hints. Full-size Firebase URLs are the only asset
// today (no resize CDN), so we lean on browser lazy/priority + a skeleton
// until decode — not inventing smaller files client-side. 2026-12-05 / LAF-185.

/** First N cards in a section: eager + high fetch priority (above the fold). */
export const FLYER_PRIORITY_COUNT = {
  list: 8,
  board: 12,
  masonry: 8,
  cards: 6,
} as const;

export type FlyerViewKind = keyof typeof FLYER_PRIORITY_COUNT;

export function flyerPriorityCount(view: FlyerViewKind): number {
  return FLYER_PRIORITY_COUNT[view];
}

/** True when this card index should load eagerly for the given view. */
export function isFlyerImagePriority(
  index: number,
  view: FlyerViewKind
): boolean {
  if (!Number.isFinite(index) || index < 0) return false;
  return index < flyerPriorityCount(view);
}

export type FlyerImgLoading = 'eager' | 'lazy';
export type FlyerImgFetchPriority = 'high' | 'low' | 'auto';

export function flyerImgLoadingAttrs(priority: boolean): {
  loading: FlyerImgLoading;
  fetchPriority: FlyerImgFetchPriority;
  decoding: 'async';
} {
  return {
    loading: priority ? 'eager' : 'lazy',
    fetchPriority: priority ? 'high' : 'auto',
    decoding: 'async',
  };
}

/** Soft placeholder while the real flyer bytes arrive / after a src swap. */
export const FLYER_THUMB_SKELETON_CLASS =
  'absolute inset-0 bg-stone-gray/80 animate-pulse pointer-events-none';

/**
 * Map / Radar AdvancedMarker flyers must always load eagerly.
 *
 * Native `loading="lazy"` uses IntersectionObserver against the viewport;
 * Google Maps marker content sits in transformed overlay panes that often
 * never count as "visible", so lazy imgs never fire load. FlyerThumb then
 * stays at opacity-0 and radar pins look like empty dark orange frames
 * (2026-12-06 / LAF-190). List/grid lazy hints stay unchanged.
 */
export function isMapMarkerFlyerPriority(_index?: number): boolean {
  return true;
}
