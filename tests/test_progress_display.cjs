const test = require('node:test');
const assert = require('node:assert/strict');
const { formatStepProgress } = require('../app/static/progress.js');

test('download shows transferred and total size with measured percentage', () => {
  const value = formatStepProgress({ step_current: 500000000, step_total: 1000000000, step_unit: 'bytes' });
  assert.deepEqual(value, { percent: 50, amount: '500 MB / 1.0 GB' });
});

test('transcription shows actual media time rather than wall-clock estimate', () => {
  const value = formatStepProgress({ step_current: 125, step_total: 180, step_unit: 'seconds' });
  assert.deepEqual(value, { percent: 69, amount: '2:05 / 3:00 of audio' });
});

test('opaque AI work has no invented percentage', () => {
  const value = formatStepProgress({ step_current: 0, step_total: null, step_unit: '' });
  assert.deepEqual(value, { percent: null, amount: 'Working…' });
});

test('unknown download size still shows actual transferred bytes', () => {
  const value = formatStepProgress({ step_current: 100000000, step_total: null, step_unit: 'bytes' });
  assert.deepEqual(value, { percent: null, amount: '100 MB downloaded · total unknown' });
});
