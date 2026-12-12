// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  accountMenuInitials,
  accountMenuName,
  cleanAccountLabel,
} from './accountLabel.ts';

test('cleanAccountLabel drops missing names stored as the string null', () => {
  assert.equal(cleanAccountLabel('null'), '');
  assert.equal(cleanAccountLabel('undefined'), '');
  assert.equal(cleanAccountLabel('  Andrew  '), 'Andrew');
});

test('accountMenuName prefers a saved username', () => {
  assert.equal(accountMenuName('Andrew', 'null', 'null'), 'Andrew');
  assert.equal(accountMenuName('', 'Ada', 'Visitor'), 'Ada Visitor');
  assert.equal(accountMenuName(null, 'null', 'null'), '');
});

test('accountMenuInitials uses the username when first and last are missing', () => {
  assert.equal(accountMenuInitials('Andrew', 'null', 'null'), 'AN');
  assert.equal(accountMenuInitials('', 'Ada', 'Visitor'), 'AV');
  assert.equal(accountMenuInitials(null, 'null', 'null'), '');
});
