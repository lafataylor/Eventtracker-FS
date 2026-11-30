// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  imageDialogCloseRowClass,
  imageDialogImageClass,
  imageDialogImageWrapClass,
  imageDialogPanelClass,
} from './imageDialogLayout.ts';

test('expanded flyer panel is full-bleed: full width, no side padding or 70vw gutters', () => {
  const cls = imageDialogPanelClass();
  assert.match(cls, /\bw-full\b/);
  assert.match(cls, /\bh-full\b/);
  assert.match(cls, /\binset-0\b/);
  assert.doesNotMatch(cls, /\bpx-\d+\b/);
  assert.doesNotMatch(cls, /70vw/);
  assert.doesNotMatch(cls, /\bmx-\d+\b/);
});

test('close row is the only horizontal inset; image wrap and img fill the rest', () => {
  assert.match(imageDialogCloseRowClass(), /\bpx-4\b/);
  assert.match(imageDialogImageWrapClass(), /\bflex-1\b/);
  assert.match(imageDialogImageClass(), /\bw-full\b/);
  assert.match(imageDialogImageClass(), /\bh-full\b/);
  assert.match(imageDialogImageClass(), /\bobject-contain\b/);
});
