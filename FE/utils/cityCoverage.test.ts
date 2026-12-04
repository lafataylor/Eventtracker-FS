// Run: npm test
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  DEFAULT_COVERAGE_RADIUS_MILES,
  MAX_COVERAGE_RADIUS_MILES,
  MIN_COVERAGE_RADIUS_MILES,
  clampCoverageMiles,
  formatCoverageMilesLabel,
  milesToMeters,
  resolveInitialCoverageMiles,
} from './cityCoverage.ts';

test('default coverage radius is 20 miles', () => {
  assert.equal(DEFAULT_COVERAGE_RADIUS_MILES, 20);
});

test('clampCoverageMiles bounds and rounds', () => {
  assert.equal(clampCoverageMiles(0), MIN_COVERAGE_RADIUS_MILES);
  assert.equal(clampCoverageMiles(-5), MIN_COVERAGE_RADIUS_MILES);
  assert.equal(clampCoverageMiles(20.4), 20);
  assert.equal(clampCoverageMiles(20.6), 21);
  assert.equal(clampCoverageMiles(999), MAX_COVERAGE_RADIUS_MILES);
  assert.equal(clampCoverageMiles(Number.NaN), DEFAULT_COVERAGE_RADIUS_MILES);
});

test('formatCoverageMilesLabel is prominent mi copy', () => {
  assert.equal(formatCoverageMilesLabel(20), '20 mi');
  assert.equal(formatCoverageMilesLabel(1), '1 mi');
});

test('milesToMeters uses statute mile', () => {
  assert.equal(milesToMeters(1), 1609.344);
  assert.equal(milesToMeters(20), 32186.88);
});

test('resolveInitialCoverageMiles prefers coverage then out-of-region', () => {
  assert.equal(resolveInitialCoverageMiles(35, 10), 35);
  assert.equal(resolveInitialCoverageMiles(null, 12), 12);
  assert.equal(resolveInitialCoverageMiles(undefined, undefined), 20);
  assert.equal(resolveInitialCoverageMiles(0, 0), 20);
});
