// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import { resolveHeaderLocations } from './headerLocations.ts';

test('empty fetch keeps SSR/cached cities', () => {
  assert.deepEqual(
    resolveHeaderLocations(['Bali', 'Berlin'], []),
    ['Bali', 'Berlin']
  );
});

test('live API adds newly registered cities without needing events', () => {
  assert.deepEqual(
    resolveHeaderLocations(
      ['Bali', 'Berlin', 'Los Angeles', 'Mexico City'],
      ['Bali', 'Berlin', 'Los Angeles', 'Mexico City', 'tokyo']
    ),
    ['Bali', 'Berlin', 'Los Angeles', 'Mexico City', 'tokyo']
  );
});

test('live API order wins; SSR-only names are kept at the end', () => {
  assert.deepEqual(
    resolveHeaderLocations(['Bali', 'Legacy Town'], ['tokyo', 'Bali']),
    ['tokyo', 'Bali', 'Legacy Town']
  );
});

test('dedupes by normalized slug across casing and spacing', () => {
  assert.deepEqual(
    resolveHeaderLocations(
      ['Los Angeles', 'mexico city'],
      ['los angeles', 'Mexico City', 'tokyo']
    ),
    ['los angeles', 'Mexico City', 'tokyo']
  );
});
