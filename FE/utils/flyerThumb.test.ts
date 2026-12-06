// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import {
  FLYER_PRIORITY_COUNT,
  FLYER_THUMB_SKELETON_CLASS,
  flyerImgLoadingAttrs,
  flyerPriorityCount,
  isFlyerImagePriority,
  isMapMarkerFlyerPriority,
} from './flyerThumb.ts';

test('priority counts cover list / board / masonry / cards', () => {
  assert.equal(flyerPriorityCount('list'), FLYER_PRIORITY_COUNT.list);
  assert.equal(flyerPriorityCount('board'), FLYER_PRIORITY_COUNT.board);
  assert.equal(flyerPriorityCount('masonry'), FLYER_PRIORITY_COUNT.masonry);
  assert.equal(flyerPriorityCount('cards'), FLYER_PRIORITY_COUNT.cards);
});

test('isFlyerImagePriority is true only for the first viewport band', () => {
  assert.equal(isFlyerImagePriority(0, 'cards'), true);
  assert.equal(isFlyerImagePriority(5, 'cards'), true);
  assert.equal(isFlyerImagePriority(6, 'cards'), false);
  assert.equal(isFlyerImagePriority(11, 'board'), true);
  assert.equal(isFlyerImagePriority(12, 'board'), false);
  assert.equal(isFlyerImagePriority(-1, 'list'), false);
});

test('flyerImgLoadingAttrs sets eager/high only when priority', () => {
  assert.deepEqual(flyerImgLoadingAttrs(true), {
    loading: 'eager',
    fetchPriority: 'high',
    decoding: 'async',
  });
  assert.deepEqual(flyerImgLoadingAttrs(false), {
    loading: 'lazy',
    fetchPriority: 'auto',
    decoding: 'async',
  });
});

test('skeleton class keeps a non-empty placeholder shell', () => {
  assert.match(FLYER_THUMB_SKELETON_CLASS, /absolute/);
  assert.match(FLYER_THUMB_SKELETON_CLASS, /animate-pulse/);
});

test('map / radar marker flyers are always priority (eager)', () => {
  assert.equal(isMapMarkerFlyerPriority(), true);
  assert.equal(isMapMarkerFlyerPriority(0), true);
  assert.equal(isMapMarkerFlyerPriority(8), true);
  assert.equal(isMapMarkerFlyerPriority(99), true);
});

test('EventMapMarkers pass isMapMarkerFlyerPriority into FlyerThumb', () => {
  const src = readFileSync(
    join(process.cwd(), 'components/Dashboard/EventsSection.tsx'),
    'utf8'
  );
  assert.match(src, /isMapMarkerFlyerPriority/);
  assert.match(src, /priority=\{isMapMarkerFlyerPriority\(index\)\}/);
  assert.doesNotMatch(src, /priority=\{index < 8\}/);
});

test('FlyerThumb reveals cached complete images without waiting onLoad', () => {
  const src = readFileSync(
    join(process.cwd(), 'components/Dashboard/FlyerThumb.tsx'),
    'utf8'
  );
  assert.match(src, /img\.complete/);
  assert.match(src, /naturalWidth/);
});

test('radar pin imgs absolute-fill the portrait frame', () => {
  const css = readFileSync(join(process.cwd(), 'styles/radar.css'), 'utf8');
  assert.match(css, /\.radar-view \.pin img\s*\{[^}]*position:\s*absolute/s);
  assert.match(css, /\.radar-view \.pin img\s*\{[^}]*inset:\s*0/s);
});
