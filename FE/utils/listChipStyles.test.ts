// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  DESKTOP_LIST_CHIP_CLASS,
  MOBILE_LIST_CHIP_CLASS,
} from './listChipStyles.ts';

test('list chips truncate inside a narrow cell instead of spilling', () => {
  for (const cls of [DESKTOP_LIST_CHIP_CLASS, MOBILE_LIST_CHIP_CLASS]) {
    assert.match(cls, /\bmin-w-0\b/);
    assert.match(cls, /\bmax-w-full\b/);
    assert.match(cls, /\btruncate\b/);
    assert.match(cls, /\bwhitespace-nowrap\b/);
    // shrink-0 blocked truncation in half-width duplicate cards (LAF-205).
    assert.doesNotMatch(cls, /(?:^|\s)shrink-0(?:\s|$)/);
  }
});
