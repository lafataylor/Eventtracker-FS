// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  adminDupesEventColClass,
  adminDupesEventRowClass,
  adminDupesEventWidthClass,
  adminDupesGroupCardClass,
  adminDupesKeepButtonClass,
} from './adminDupesCompare.ts';

test('event row stays flex-wrap with tighter gap on phone', () => {
  const cls = adminDupesEventRowClass();
  assert.match(cls, /\bflex\b/);
  assert.match(cls, /\bflex-wrap\b/);
  assert.match(cls, /\bgap-2\b/);
  assert.match(cls, /\bmd:gap-4\b/);
});

test('event column is half-width on phone so two sit side-by-side', () => {
  const cls = adminDupesEventColClass(false);
  // Half of gap-2 (0.5rem) → calc(50% - 0.25rem); not full-width stack.
  assert.match(cls, /w-\[calc\(50%-0\.25rem\)\]/);
  assert.match(cls, /\bmd:w-56\b/);
  assert.match(cls, /\bmin-w-0\b/);
  assert.doesNotMatch(cls, /(?:^|\s)w-56(?:\s|$)/);
  assert.doesNotMatch(cls, /(?:^|\s)w-full(?:\s|$)/);
});

test('focused event column keeps the orange ring', () => {
  const cls = adminDupesEventColClass(true);
  assert.match(cls, /\bring-2\b/);
  assert.match(cls, /\bring-beaming-orange\b/);
});

test('inner shells fill the column on phone and stay w-56 from md', () => {
  const cls = adminDupesEventWidthClass();
  assert.match(cls, /\bw-full\b/);
  assert.match(cls, /\bmd:w-56\b/);
  assert.doesNotMatch(cls, /(?:^|\s)w-56(?:\s|$)/);
});

test('Keep button matches column width on phone', () => {
  const cls = adminDupesKeepButtonClass();
  assert.match(cls, /\bw-full\b/);
  assert.match(cls, /\bmd:w-56\b/);
  assert.match(cls, /\bbg-beaming-orange\b/);
  assert.doesNotMatch(cls, /(?:^|\s)w-56(?:\s|$)/);
});

test('group card pads less on phone', () => {
  const idle = adminDupesGroupCardClass(false);
  assert.match(idle, /\bp-3\b/);
  assert.match(idle, /\bmd:p-6\b/);
  assert.doesNotMatch(idle, /(?:^|\s)p-6(?:\s|$)/);
  assert.doesNotMatch(idle, /\bring-2\b/);

  const active = adminDupesGroupCardClass(true);
  assert.match(active, /\bring-2\b/);
  assert.match(active, /\bring-beaming-orange\b/);
});
