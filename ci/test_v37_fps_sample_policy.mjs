import assert from 'node:assert/strict';
import { collectValidFrameIntervals, DEFAULT_MAX_VALID_FRAME_MS } from './v37-fps-sample-policy.mjs';

const frames = [
  -1, 0, 0.05, 0.1, 0.11, 16.7, 999, 1000, 2500, 9000, 30000,
  30000.1, 60000, Number.NaN, Number.POSITIVE_INFINITY
];
assert.deepEqual(
  collectValidFrameIntervals(frames),
  [0.11, 16.7, 999, 1000, 2500, 9000, 30000]
);
assert.equal(DEFAULT_MAX_VALID_FRAME_MS, 30000);
assert.deepEqual(
  collectValidFrameIntervals([1000, 1500, 25000, 30001], 25000),
  [1000, 1500, 25000]
);
assert.throws(() => collectValidFrameIntervals([16], 0), RangeError);
assert.throws(() => collectValidFrameIntervals([16], Number.NaN), RangeError);
assert.throws(() => collectValidFrameIntervals(null), TypeError);
console.log('V37 FPS frame sample policy PASS slowFramesIncluded=true maxFrameMs=30000');