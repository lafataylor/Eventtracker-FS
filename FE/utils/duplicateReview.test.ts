// Run: npm test
//
// Owner 2026-11-14: duplicates review should be Enter / arrows / Space,
// not a mouse hunt. The fuller flyer starts selected; arrows change that
// pick; Space pins an extra card so two of three can stay.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  arrowPicks,
  dupeReasonChipClass,
  dupeReasonChipStyle,
  groupHeaderLabels,
  groupReasonChips,
  idsToKeep,
  initialKeepId,
  matchIdsForSelectedGroups,
  moveFocus,
  reviewKeyAction,
  togglePinned,
} from './duplicateReview.ts';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

test('the suggested flyer is the starting pick', () => {
  assert.equal(initialKeepId([10, 20, 30], 20), 20);
});

test('a missing suggestion falls back to the first card', () => {
  assert.equal(initialKeepId([10, 20, 30], 99), 10);
  assert.equal(initialKeepId([10, 20], null), 10);
});

test('arrows wrap around the group', () => {
  assert.equal(moveFocus([10, 20, 30], 10, 1), 20);
  assert.equal(moveFocus([10, 20, 30], 30, 1), 10);
  assert.equal(moveFocus([10, 20, 30], 10, -1), 30);
});

test('a lone pick follows the arrow so Enter keeps the new card', () => {
  const moved = arrowPicks([10, 20, 30], [10], 10, 1, false);
  assert.deepEqual(moved, { picks: [20], focus: 20 });
  assert.deepEqual(idsToKeep(moved.picks, moved.focus), [20]);
});

test('once an extra is pinned, arrows only move the cursor', () => {
  const moved = arrowPicks([10, 20, 30], [10, 20], 20, 1, true);
  assert.deepEqual(moved.picks, [10, 20]);
  assert.equal(moved.focus, 30);
});

test('enter keeps, brackets keep-all and delete-all, arrows only move', () => {
  assert.deepEqual(reviewKeyAction('Enter'), { type: 'keep' });
  assert.deepEqual(reviewKeyAction('['), { type: 'keep_all' });
  assert.deepEqual(reviewKeyAction(']'), { type: 'delete_all' });
  assert.equal(reviewKeyAction('a'), null);
  assert.equal(reviewKeyAction('Delete'), null);
  assert.deepEqual(reviewKeyAction('ArrowRight'), { type: 'arrow', direction: 1 });
  assert.deepEqual(reviewKeyAction('ArrowLeft'), { type: 'arrow', direction: -1 });
  assert.equal(reviewKeyAction('x'), null);
});

test('bulk delete collects match ids from every selected group', () => {
  // Owner 2026-12-06: Select all loaded → Delete all must cover each
  // selected group, not stop after the first card's pairs.
  const groups = [
    { key: 10, pairs: [{ match_id: 101 }, { match_id: 102 }] },
    { key: 20, pairs: [{ match_id: 201 }] },
    { key: 30, pairs: [{ match_id: 301 }, { match_id: 302 }] },
  ];
  assert.deepEqual(
    matchIdsForSelectedGroups(groups, new Set([10, 30])),
    [101, 102, 301, 302],
  );
  assert.deepEqual(matchIdsForSelectedGroups(groups, [20]), [201]);
  assert.deepEqual(matchIdsForSelectedGroups(groups, new Set()), []);
});

test('duplicates page posts one bulk resolve for the whole selection', () => {
  const page = path.join(
    path.dirname(fileURLToPath(import.meta.url)),
    '../pages/admin/duplicates/index.tsx',
  );
  const src = fs.readFileSync(page, 'utf8');
  assert.match(src, /matchIdsForSelectedGroups\(groups, selectedGroups\)/);
  assert.match(src, /await resolveEventMatchGroup\(matchIds, action\)/);
  assert.doesNotMatch(src, /for \(const g of picked\)/);
});

test('space pins a second listing and never leaves the set empty', () => {
  assert.deepEqual(togglePinned([10], 20), [10, 20]);
  assert.deepEqual(togglePinned([10, 20], 20), [10]);
  assert.deepEqual(togglePinned([10], 10), [10]);
});

test('strong clusters may say one event and up to percent', () => {
  assert.deepEqual(
    groupHeaderLabels({
      eventCount: 3,
      strong: true,
      pairs: [{ score: 91, match_type: 'fuzzy' }, { score: 90, match_type: 'fuzzy' }],
    }),
    { title: '3 listings, one event', match: 'up to 91% match' },
  );
  assert.deepEqual(
    groupHeaderLabels({
      eventCount: 2,
      strong: true,
      pairs: [{ score: 0, match_type: 'exact_link' }],
    }),
    { title: '2 listings, one event', match: 'same Instagram post' },
  );
});

test('weak pairs do not claim one event or up to the max percent', () => {
  assert.deepEqual(
    groupHeaderLabels({
      eventCount: 2,
      strong: false,
      pairs: [{ score: 80, match_type: 'fuzzy' }],
    }),
    { title: '2 listings', match: '80% match' },
  );
});

test('weak pairs do not claim one event even if a high score sits nearby', () => {
  // Partition keeps weak edges pairwise; a lone weak card never says
  // "one event". Header still shows that pair's own score.
  assert.deepEqual(
    groupHeaderLabels({
      eventCount: 2,
      strong: false,
      pairs: [{ score: 85, match_type: 'fuzzy' }],
    }),
    { title: '2 listings', match: '85% match' },
  );
});

test('atomic chips are the intersection across pairs, not the union', () => {
  // Owner 2026-12-02: Flyer from one edge + Place/Time from another must
  // not light Flyer+Title+Place+Time on the group header.
  assert.deepEqual(
    groupReasonChips([
      {
        chips: [
          { id: 'title', label: 'Title', color: '#38BDF8' },
          { id: 'place', label: 'Place', color: '#F59E0B' },
        ],
      },
      {
        chips: [
          { id: 'place', label: 'Place', color: '#F59E0B' },
          { id: 'time', label: 'Time/day', color: '#A78BFA' },
        ],
      },
    ]),
    [{ id: 'place', label: 'Place', color: '#F59E0B' }],
  );
});

test('heterogeneous pair reasons yield no shared chips', () => {
  assert.deepEqual(
    groupReasonChips([
      {
        chips: [{ id: 'flyer', label: 'Flyer', color: '#FB7185' }],
      },
      {
        chips: [
          { id: 'place', label: 'Place', color: '#F59E0B' },
          { id: 'time', label: 'Time/day', color: '#A78BFA' },
        ],
      },
      {
        chips: [{ id: 'title', label: 'Title', color: '#38BDF8' }],
      },
    ]),
    [],
  );
});

test('reason chips fall back when the API omits chips', () => {
  assert.deepEqual(groupReasonChips([{ match_type: 'exact_link' }]), [
    { id: 'instagram', label: 'Instagram link', color: '#34D399' },
  ]);
  assert.deepEqual(groupReasonChips([{ match_type: 'fuzzy' }]), [
    { id: 'title', label: 'Title', color: '#38BDF8' },
  ]);
});

test('chip style uses the owner-picked hex colors', () => {
  assert.deepEqual(dupeReasonChipStyle('#FB7185'), {
    borderColor: '#FB7185',
    color: '#FB7185',
  });
  assert.match(dupeReasonChipClass(), /inline-flex/);
  // LAF-132: collapse text-xs line-height so the label centers in the pill.
  assert.match(dupeReasonChipClass(), /leading-none/);
  assert.match(dupeReasonChipClass(), /items-center/);
  assert.match(dupeReasonChipClass(), /justify-center/);
});

test('poster chip label is Same account (slate)', () => {
  // Empty label forces FALLBACK_ATOMIC so a rename cannot drift unnoticed.
  assert.deepEqual(
    groupReasonChips([
      { chips: [{ id: 'poster', label: '', color: '#94A3B8' }] },
    ]),
    [{ id: 'poster', label: 'Same account', color: '#94A3B8' }],
  );
});
