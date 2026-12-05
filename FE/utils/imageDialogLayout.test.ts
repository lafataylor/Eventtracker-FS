// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  imageDialogBackdropClass,
  imageDialogCloseClass,
  imageDialogFrameClass,
  imageDialogImageClass,
} from './imageDialogLayout.ts';

test('backdrop fills the viewport and is the dismiss surface (no solid gray panel)', () => {
  const cls = imageDialogBackdropClass();
  assert.match(cls, /\bfixed\b/);
  assert.match(cls, /w-\[100vw\]/);
  assert.match(cls, /h-\[100vh\]/);
  // Above public EventDetails (z-[60]) and city sticky header (z-50).
  assert.match(cls, /z-\[70\]/);
  // Opaque slate chrome above/below the photo was the complaint after #68.
  assert.doesNotMatch(cls, /bg-slate-black/);
  assert.doesNotMatch(cls, /\bpx-\d+\b/);
  assert.doesNotMatch(cls, /70vw/);
});

test('frame shrink-wraps the photo so empty space above/below is tappable backdrop', () => {
  const cls = imageDialogFrameClass();
  assert.match(cls, /\brelative\b/);
  assert.match(cls, /\bw-fit\b/);
  assert.match(cls, /\bh-fit\b/);
  assert.match(cls, /\bmax-w-full\b/);
  assert.match(cls, /\bmax-h-full\b/);
  assert.doesNotMatch(cls, /bg-slate-black/);
  assert.doesNotMatch(cls, /\bpt-\d+\b/);
  assert.doesNotMatch(cls, /\bpb-\d+\b/);
});

test('image is raw photo sized to the viewport, not stretched into letterbox chrome', () => {
  const cls = imageDialogImageClass();
  assert.match(cls, /\bmax-w-full\b/);
  assert.match(cls, /max-h-\[100vh\]/);
  assert.match(cls, /\bw-auto\b/);
  assert.match(cls, /\bh-auto\b/);
  // Token check: max-w-full must not count as a lone w-full stretch.
  assert.doesNotMatch(cls, /(?:^|\s)w-full(?:\s|$)/);
  assert.doesNotMatch(cls, /(?:^|\s)h-full(?:\s|$)/);
});

test('close control sits on the image top-right, not a separate chrome row', () => {
  const cls = imageDialogCloseClass();
  assert.match(cls, /\babsolute\b/);
  assert.match(cls, /\btop-2\b/);
  assert.match(cls, /\bright-2\b/);
});
