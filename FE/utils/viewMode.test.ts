// Run: npm test
//
// Desktop opens in masonry; phone opens in list. Icon order is different
// on each. 2026-11-15: owner asked for masonry / list / grid / cards on
// desktop, and grid / list / masonry / cards on mobile.
// 2026-11-15: phone uses a dropdown; chosen view sticks in localStorage.
// 2026-11-19: phone default changed from grid (board) to list.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  ADMIN_ONLY_VIEW_MODES,
  clampViewMode,
  defaultViewMode,
  isAdminOnlyViewMode,
  isViewMode,
  readStoredViewMode,
  resolveInitialViewMode,
  VIEW_MODE_MENU_LABELS,
  VIEW_MODE_ORDER,
  VIEW_MODE_STORAGE_KEY,
  viewModeOrderForAccess,
  writeStoredViewMode,
} from './viewMode.ts';

test('desktop default is masonry; phone default is list', () => {
  assert.equal(defaultViewMode(1280), 'masonry');
  assert.equal(defaultViewMode(768), 'masonry');
  assert.equal(defaultViewMode(767), 'list');
  assert.equal(defaultViewMode(375), 'list');
});

test('desktop icon order is masonry, list, grid, cards, radar', () => {
  assert.deepEqual(VIEW_MODE_ORDER.desktop, [
    'masonry',
    'list',
    'board',
    'flyer',
    'radar',
  ]);
});

test('phone icon order is grid, list, masonry, cards, radar', () => {
  assert.deepEqual(VIEW_MODE_ORDER.mobile, [
    'board',
    'list',
    'masonry',
    'flyer',
    'radar',
  ]);
});

test('menu labels match product names for the five views', () => {
  assert.equal(VIEW_MODE_MENU_LABELS.masonry, 'Masonry');
  assert.equal(VIEW_MODE_MENU_LABELS.list, 'List');
  assert.equal(VIEW_MODE_MENU_LABELS.board, 'Grid');
  assert.equal(VIEW_MODE_MENU_LABELS.flyer, 'Cards');
  assert.equal(VIEW_MODE_MENU_LABELS.radar, 'Radar');
});

test('isViewMode accepts only the five modes', () => {
  assert.equal(isViewMode('masonry'), true);
  assert.equal(isViewMode('list'), true);
  assert.equal(isViewMode('board'), true);
  assert.equal(isViewMode('flyer'), true);
  assert.equal(isViewMode('radar'), true);
  assert.equal(isViewMode('grid'), false);
  assert.equal(isViewMode(''), false);
  assert.equal(isViewMode(null), false);
  assert.equal(isViewMode(undefined), false);
});

test('stored view mode is read and written through localStorage', () => {
  const store = new Map<string, string>();
  const original = globalThis.localStorage;

  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: {
      getItem: (key: string) => (store.has(key) ? store.get(key)! : null),
      setItem: (key: string, value: string) => {
        store.set(key, value);
      },
      removeItem: (key: string) => {
        store.delete(key);
      },
    },
  });

  try {
    assert.equal(readStoredViewMode(), null);

    writeStoredViewMode('list');
    assert.equal(store.get(VIEW_MODE_STORAGE_KEY), 'list');
    assert.equal(readStoredViewMode(), 'list');

    store.set(VIEW_MODE_STORAGE_KEY, 'not-a-mode');
    assert.equal(readStoredViewMode(), null);

    assert.equal(resolveInitialViewMode(375), 'list');
    writeStoredViewMode('flyer');
    assert.equal(resolveInitialViewMode(375), 'flyer');
    assert.equal(resolveInitialViewMode(1280), 'flyer');
  } finally {
    Object.defineProperty(globalThis, 'localStorage', {
      configurable: true,
      value: original,
    });
  }
});

test('Radar is the only admin-only view mode', () => {
  assert.deepEqual(ADMIN_ONLY_VIEW_MODES, ['radar']);
  assert.equal(isAdminOnlyViewMode('radar'), true);
  assert.equal(isAdminOnlyViewMode('list'), false);
  assert.equal(isAdminOnlyViewMode('board'), false);
  assert.equal(isAdminOnlyViewMode('masonry'), false);
  assert.equal(isAdminOnlyViewMode('flyer'), false);
});

test('non-admins do not see Radar in the view switcher order', () => {
  assert.deepEqual(viewModeOrderForAccess('desktop', false), [
    'masonry',
    'list',
    'board',
    'flyer',
  ]);
  assert.deepEqual(viewModeOrderForAccess('mobile', false), [
    'board',
    'list',
    'masonry',
    'flyer',
  ]);
  assert.deepEqual(
    viewModeOrderForAccess('desktop', true),
    VIEW_MODE_ORDER.desktop
  );
  assert.deepEqual(
    viewModeOrderForAccess('mobile', true),
    VIEW_MODE_ORDER.mobile
  );
});

test('clampViewMode falls back from Radar for non-admins', () => {
  assert.equal(clampViewMode('radar', false, 375), 'list');
  assert.equal(clampViewMode('radar', false, 1280), 'masonry');
  assert.equal(clampViewMode('radar', true, 375), 'radar');
  assert.equal(clampViewMode('list', false, 1280), 'list');
  assert.equal(clampViewMode('board', false, 375), 'board');
});

test('resolveInitialViewMode ignores stored Radar for non-admins', () => {
  const store = new Map<string, string>();
  const original = globalThis.localStorage;

  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: {
      getItem: (key: string) => (store.has(key) ? store.get(key)! : null),
      setItem: (key: string, value: string) => {
        store.set(key, value);
      },
      removeItem: (key: string) => {
        store.delete(key);
      },
    },
  });

  try {
    writeStoredViewMode('radar');
    assert.equal(resolveInitialViewMode(375, false), 'list');
    assert.equal(resolveInitialViewMode(1280, false), 'masonry');
    assert.equal(resolveInitialViewMode(375, true), 'radar');
    assert.equal(resolveInitialViewMode(1280, true), 'radar');
  } finally {
    Object.defineProperty(globalThis, 'localStorage', {
      configurable: true,
      value: original,
    });
  }
});
