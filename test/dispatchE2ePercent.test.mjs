import test from 'node:test';
import assert from 'node:assert/strict';

import { clampPercent } from '../src/dispatchE2ePercent.mjs';

test('returns 0 for values below 0', () => {
  assert.equal(clampPercent(-1), 0);
  assert.equal(clampPercent(-0.5), 0);
  assert.equal(clampPercent(-1000), 0);
});

test('returns 100 for values above 100', () => {
  assert.equal(clampPercent(101), 100);
  assert.equal(clampPercent(100.5), 100);
  assert.equal(clampPercent(1e6), 100);
});

test('preserves values between 0 and 100', () => {
  assert.equal(clampPercent(0), 0);
  assert.equal(clampPercent(0.5), 0.5);
  assert.equal(clampPercent(42), 42);
  assert.equal(clampPercent(99.9), 99.9);
  assert.equal(clampPercent(100), 100);
});