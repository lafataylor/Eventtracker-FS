// Run: npm test
// 2026-12-13: genres and offerings can Add or Overwrite; other fields cannot
// choose Add. A saved Enforce rule still reads as Overwrite.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  coerceModeForField,
  isListDetailField,
  modeLabel,
  modesForField,
} from './accountDetailModes.ts';

const here = dirname(fileURLToPath(import.meta.url));
const editorSrc = readFileSync(
  join(here, '../components/Admin/AccountDetailsEditor.tsx'),
  'utf8',
);
const detailsPageSrc = readFileSync(
  join(here, '../pages/admin/details/index.tsx'),
  'utf8',
);

test('genres and offerings are list fields; artist is not', () => {
  assert.equal(isListDetailField('genres'), true);
  assert.equal(isListDetailField('offering'), true);
  assert.equal(isListDetailField('artist'), false);
  assert.equal(isListDetailField('venue_name'), false);
});

test('list fields offer Fallback, Add, and Overwrite', () => {
  assert.deepEqual(modesForField('genres'), ['fallback', 'add', 'enforce']);
  assert.deepEqual(modesForField('offering'), ['fallback', 'add', 'enforce']);
});

test('single-value fields offer Fallback and Overwrite, not Add', () => {
  assert.deepEqual(modesForField('artist'), ['fallback', 'enforce']);
  assert.deepEqual(modesForField('venue_name'), ['fallback', 'enforce']);
  assert.equal(modesForField('price').includes('add'), false);
});

test('a saved Enforce rule still reads as Overwrite', () => {
  assert.equal(modeLabel('enforce', 'offering'), 'Overwrite');
  assert.equal(modeLabel('enforce', 'artist'), 'Overwrite');
  assert.equal(modeLabel('add', 'genres'), 'Add');
  assert.equal(modeLabel('fallback', 'price'), 'Fallback');
});

test('Add on a single-value field becomes Overwrite, never Add', () => {
  assert.equal(coerceModeForField('add', 'artist'), 'enforce');
  assert.equal(coerceModeForField('add', 'offering'), 'add');
  assert.equal(coerceModeForField('enforce', 'genres'), 'enforce');
});

test('Edit details editor uses the shared mode helper and names Add and Overwrite', () => {
  assert.match(editorSrc, /accountDetailModes/);
  assert.match(editorSrc, /modesForField/);
  assert.match(editorSrc, /modeLabel/);
  assert.match(editorSrc, /Add/);
  assert.match(editorSrc, /Overwrite/);
  assert.match(editorSrc, /used only when AI extracts nothing/);
  assert.doesNotMatch(editorSrc, /always overwrites the AI value/);
});

test('dialog and older Details page helper text no longer say Enforce always overwrites list fields', () => {
  assert.doesNotMatch(editorSrc, /always\s+overwrites what the AI extracts/);
  assert.doesNotMatch(detailsPageSrc, /always\s+overwrites what the AI extracts/);
  assert.match(editorSrc, /Fallback/);
  assert.match(detailsPageSrc, /Fallback/);
  assert.match(editorSrc, /Overwrite/);
  assert.match(detailsPageSrc, /Add/);
});
