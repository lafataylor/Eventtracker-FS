import { useEffect, useState } from 'react';

export type ViewMode = 'flyer' | 'list' | 'board' | 'masonry' | 'radar';

export type ViewModeLayout = 'desktop' | 'mobile';

// Tailwind `md` is 768px. Same cutoff the two ViewModeToggle copies use
// (hidden md:inline-flex vs md:hidden).
export const VIEW_MODE_MD_PX = 768;

// Desktop: masonry, list, grid (board), cards (flyer), radar.
// Phone: grid, list, masonry, cards, radar.
export const VIEW_MODE_ORDER: Record<ViewModeLayout, readonly ViewMode[]> = {
  desktop: ['masonry', 'list', 'board', 'flyer', 'radar'],
  mobile: ['board', 'list', 'masonry', 'flyer', 'radar'],
};

// 2026-12-04: owner — map/Radar listing views are signed-in admin only for
// now. Regular and logged-out users keep list/grid/cards/masonry.
export const ADMIN_ONLY_VIEW_MODES: readonly ViewMode[] = ['radar'];

// Short names for the mobile dropdown menu (aria labels keep the longer form).
export const VIEW_MODE_MENU_LABELS: Record<ViewMode, string> = {
  masonry: 'Masonry',
  list: 'List',
  board: 'Grid',
  flyer: 'Cards',
  radar: 'Radar',
};

export const VIEW_MODE_STORAGE_KEY = 'lafaslist.viewMode';

// 2026-11-19: owner asked for list as the phone default (was grid/board).
// Desktop stays masonry. Stored preference in localStorage still wins.
export const defaultViewMode = (width: number): ViewMode =>
  width < VIEW_MODE_MD_PX ? 'list' : 'masonry';

export function isViewMode(value: unknown): value is ViewMode {
  return (
    value === 'flyer' ||
    value === 'list' ||
    value === 'board' ||
    value === 'masonry' ||
    value === 'radar'
  );
}

export function isAdminOnlyViewMode(mode: ViewMode): boolean {
  return (ADMIN_ONLY_VIEW_MODES as readonly string[]).includes(mode);
}

export function viewModeOrderForAccess(
  layout: ViewModeLayout,
  allowAdminMapViews: boolean
): readonly ViewMode[] {
  const order = VIEW_MODE_ORDER[layout];
  if (allowAdminMapViews) return order;
  return order.filter((mode) => !isAdminOnlyViewMode(mode));
}

// Non-admins who somehow hold Radar (stale localStorage, deep link) land on
// the width default — list on phone, masonry on desktop.
export function clampViewMode(
  mode: ViewMode,
  allowAdminMapViews: boolean,
  width: number
): ViewMode {
  if (allowAdminMapViews || !isAdminOnlyViewMode(mode)) return mode;
  return defaultViewMode(width);
}

export function readStoredViewMode(): ViewMode | null {
  try {
    if (typeof localStorage === 'undefined') return null;
    const raw = localStorage.getItem(VIEW_MODE_STORAGE_KEY);
    return isViewMode(raw) ? raw : null;
  } catch {
    return null;
  }
}

export function writeStoredViewMode(mode: ViewMode): void {
  try {
    if (typeof localStorage === 'undefined') return;
    localStorage.setItem(VIEW_MODE_STORAGE_KEY, mode);
  } catch {
    // Private mode / quota — preference just will not stick.
  }
}

export function resolveInitialViewMode(
  width: number,
  allowAdminMapViews = true
): ViewMode {
  const stored = readStoredViewMode();
  const resolved = stored ?? defaultViewMode(width);
  return clampViewMode(resolved, allowAdminMapViews, width);
}

export function useViewMode(
  allowAdminMapViews = false
): [ViewMode, (mode: ViewMode) => void] {
  // SSR and first paint match desktop so the HTML hydrates cleanly.
  // After mount: stored preference wins, else width-based default.
  // 2026-12-04: allowAdminMapViews gates Radar (signed-in admin only).
  // Default false so call sites that forget auth stay public-safe.
  const [viewMode, setViewModeState] = useState<ViewMode>('masonry');

  useEffect(() => {
    const width = window.innerWidth;
    const next = resolveInitialViewMode(width, allowAdminMapViews);
    setViewModeState(next);
    // Drop a stored Radar preference for non-admins so refresh stays on list/grid.
    if (!allowAdminMapViews && isAdminOnlyViewMode(readStoredViewMode() ?? 'list')) {
      writeStoredViewMode(next);
    }
  }, [allowAdminMapViews]);

  const setViewMode = (mode: ViewMode) => {
    const width = typeof window !== 'undefined' ? window.innerWidth : VIEW_MODE_MD_PX;
    const next = clampViewMode(mode, allowAdminMapViews, width);
    setViewModeState(next);
    writeStoredViewMode(next);
  };

  return [viewMode, setViewMode];
}
