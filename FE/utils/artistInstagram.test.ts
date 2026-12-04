import assert from 'node:assert/strict';
import test from 'node:test';

import {
  artistDisplayParts,
  instagramProfileUrl,
  normalizeIgHandle,
  parseArtistInstagram,
} from './artistInstagram.ts';

test('normalizeIgHandle strips @ and profile URLs', () => {
  assert.equal(normalizeIgHandle('@DJ_Foo'), 'dj_foo');
  assert.equal(
    normalizeIgHandle('https://www.instagram.com/oraj_music/'),
    'oraj_music'
  );
  assert.equal(normalizeIgHandle('instagram.com/p/AbC123'), '');
});

test('parseArtistInstagram reads JSON string or list', () => {
  const raw = JSON.stringify([
    { name: 'Nuge', handle: 'nuge666' },
    { name: 'Oraj', handle: '@oraj_music' },
  ]);
  assert.deepEqual(parseArtistInstagram(raw), [
    { name: 'Nuge', handle: 'nuge666' },
    { name: 'Oraj', handle: 'oraj_music' },
  ]);
  assert.deepEqual(parseArtistInstagram(null), []);
  assert.deepEqual(parseArtistInstagram('not-json'), []);
});

test('artistDisplayParts links matching names only', () => {
  const parts = artistDisplayParts('Nuge, Oraj, Friend', [
    { name: 'Nuge', handle: 'nuge666' },
    { name: 'Oraj', handle: 'oraj_music' },
  ]);
  assert.equal(parts[0].url, 'https://www.instagram.com/nuge666/');
  assert.equal(parts[1].url, 'https://www.instagram.com/oraj_music/');
  assert.equal(parts[2].url, null);
});

test('instagramProfileUrl', () => {
  assert.equal(
    instagramProfileUrl('nuge666'),
    'https://www.instagram.com/nuge666/'
  );
  assert.equal(instagramProfileUrl(''), null);
});
