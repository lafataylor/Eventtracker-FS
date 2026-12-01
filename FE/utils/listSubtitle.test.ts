// Run: npm test
//
// List-card subtitle under the title: Artist → Host → Promoter (LAF-109).
// Style tags must never appear here — they live on chips only.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { listSubtitle } from './listSubtitle.ts';

const here = dirname(fileURLToPath(import.meta.url));
const eventCardSrc = readFileSync(
  join(here, '../components/Dashboard/EventCard.tsx'),
  'utf8'
);
const helperSrc = readFileSync(join(here, 'listSubtitle.ts'), 'utf8');

test('prefers artist over host/promoter', () => {
  assert.equal(
    listSubtitle({
      title: 'Open Mic Night',
      artist: 'DJ Maya',
      host: 'Soul Collective',
      promoter: 'Night Owl',
    }),
    'DJ Maya'
  );
});

test('falls back to host, then promoter, when artist is empty', () => {
  assert.equal(
    listSubtitle({
      title: 'Open Mic Night',
      artist: '',
      host: 'Soul Collective',
      promoter: 'Night Owl',
    }),
    'Soul Collective'
  );
  assert.equal(
    listSubtitle({
      title: 'Open Mic Night',
      artist: null,
      host: null,
      promoter: 'Night Owl',
    }),
    'Night Owl'
  );
});

test('skips a candidate that merely repeats the title', () => {
  assert.equal(
    listSubtitle({
      title: 'DJ Maya',
      artist: 'DJ Maya',
      host: 'Soul Collective',
    }),
    'Soul Collective'
  );
  assert.equal(
    listSubtitle({
      title: 'Soul Collective',
      artist: '',
      host: 'Soul Collective',
      promoter: 'Night Owl',
    }),
    'Night Owl'
  );
  assert.equal(
    listSubtitle({
      title: 'Open Mic Night',
      artist: 'Open Mic Night',
      host: 'Open Mic Night',
      promoter: 'Open Mic Night',
    }),
    ''
  );
});

test('returns empty when artist and host/promoter are blank', () => {
  assert.equal(
    listSubtitle({
      title: 'Open Mic Night',
      artist: '  ',
      host: null,
      promoter: undefined,
    }),
    ''
  );
});

test('takes the first |==| token only', () => {
  assert.equal(
    listSubtitle({
      title: 'Night',
      artist: 'DJ Maya|==|Other Act',
    }),
    'DJ Maya'
  );
});

test('helper source never takes a genres field', () => {
  assert.doesNotMatch(helperSrc, /\bgenres\s*[?:]/);
  assert.doesNotMatch(helperSrc, /firstToken\([^)]*genre/i);
});

test('EventCard uses listSubtitle helper for mobile and desktop list', () => {
  assert.match(eventCardSrc, /from '\.\.\/\.\.\/utils\/listSubtitle'/);
  assert.match(eventCardSrc, /resolveListSubtitle\(\{/);
  // No inline genre fallback in the card subtitle chain.
  assert.doesNotMatch(eventCardSrc, /firstToken\(event\.genres\)/);
});
